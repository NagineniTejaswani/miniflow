from dataclasses import dataclass
import os
import threading
import docker
from docker.errors import APIError, ImageNotFound
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import ReadTimeout
from docker.errors import DockerException

from .executor import FailureKind, JobResult
from .models import Job
from pathlib import Path
import time
from docker.errors import NotFound

from .executor import kind_for
from .recovery import ContainerInfo

APPROVED_PREFIXES = ("miniflow-",)
APPROVED_IMAGES = {"alpine:3.20", "python:3.12-slim"}
_STATUS = {"created": "created", "running": "running", "restarting": "running",
           "paused": "running", "exited": "exited", "dead": "exited"}

class ImageNotApproved(Exception):
    """Raised when a job asks for an image that is not on the allowlist."""


@dataclass
class ContainerResult:
    exit_code: int
    stdout: str
    stderr: str
    oom_killed: bool
    timed_out: bool
    container_id: str
    cancelled: bool = False

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.cancelled

    @property
    def reason(self) -> str:
        if self.timed_out:
            return "timed out"
        if self.cancelled:
            return "cancelled"
        if self.oom_killed:
            return "out of memory"
        if self.exit_code != 0:
            return f"exit code {self.exit_code}"
        return "ok"


class DockerExecutor:

    def __init__(self, approved_images: set[str] | None = None,
        workspace: str | None = None,retain: bool = False) -> None:
        self.approved_images = approved_images or APPROVED_IMAGES
        self.workspace = workspace
        self._client = None
        self._client_lock = threading.Lock()
        self._image_lock = threading.Lock()
        self._cancel = threading.Event()
        self.retain = retain

    POLL_SECONDS = 0.1

    @property
    def client(self):
        with self._client_lock:
            if self._client is None:
                self._client = docker.from_env()
        return self._client

    def _image_exists(self, image: str) -> bool:
        try:
            self.client.images.get(image)
            return True
        except ImageNotFound:
            # second opinion: ask Docker to list by name
            return bool(self.client.images.list(name=image))

    def _ensure_image(self, image: str) -> None:
        with self._image_lock:
            if self._image_exists(image):
                return
            if image.startswith(APPROVED_PREFIXES):
                raise ImageNotApproved(
                    f"Image '{image}' not built. "
                    f"Run: python scripts/build_images.py")
            self.client.images.pull(image)

    def cancel_all(self) -> None:
        """Ask every running job to stop. Thread-safe. One-way: use a fresh executor per run."""
        self._cancel.set()

    def _stop(self, container, grace: int) -> None:
        """SIGTERM, wait `grace` seconds, then SIGKILL."""
        try:
            container.stop(timeout=grace)
        except APIError:
            pass            # the forced remove() in run()'s finally is the last resort

    def _wait(self, container, timeout: float, grace: int) -> tuple[bool, bool]:
        """Poll until the container ends. Returns (timed_out, cancelled).
        ORDER MATTERS: 'already exited' is checked first, so a job that
        finished on its own is never reported as cancelled or timed out."""
        deadline = time.monotonic() + timeout
        while True:
            container.reload()
            if container.status in ("exited", "dead"):
                return False, False
            if self._cancel.is_set():
                self._stop(container, grace)
                return False, True
            if time.monotonic() >= deadline:
                self._stop(container, grace)
                return True, False
            time.sleep(self.POLL_SECONDS)

    def _host_workspace_path(self) -> str:
        """Translate container-internal workspace paths to host paths for sibling containers."""
        workspace_path = Path(self.workspace).resolve()
        runs_dir = Path(os.environ.get("MINIFLOW_RUNS_DIR", "runs")).resolve()
        host_runs_dir = os.environ.get("MINIFLOW_HOST_RUNS_DIR", "").strip()

        if not host_runs_dir and Path("/.dockerenv").exists():
            hostname = os.environ.get("HOSTNAME", "")
            if hostname:
                try:
                    mounts = self.client.containers.get(hostname).attrs.get("Mounts", [])
                    target = str(runs_dir)
                    for m in mounts:
                        if m.get("Destination") == target and m.get("Source"):
                            host_runs_dir = m["Source"]
                            break
                except Exception:
                    pass

        if host_runs_dir:
            try:
                rel = workspace_path.relative_to(runs_dir).as_posix()
                base = host_runs_dir.rstrip("/\\")
                return base if rel == "." else f"{base}/{rel}"
            except ValueError:
                pass

        return str(workspace_path)

    def run(self, image: str, command: list[str], timeout: int = 60,
            mem_limit: str = "128m", grace: int = 5,labels: dict | None = None) -> ContainerResult:
        if image not in self.approved_images and not image.startswith(APPROVED_PREFIXES):
            raise ImageNotApproved(f"Image '{image}' is not approved")

        if self._cancel.is_set():            # cancelled before we even started
            return ContainerResult(-1, "", "", False, False, "", cancelled=True)

        self._ensure_image(image)

        volumes = {}
        if self.workspace:
            host_dir = self._host_workspace_path()
            volumes[host_dir] = {"bind": "/workspace", "mode": "rw"}

        container = self.client.containers.create(
            image,
            command,
            mem_limit=mem_limit,
            memswap_limit=mem_limit,
            nano_cpus=1_000_000_000,
            pids_limit=128,
            network_mode="none",
            volumes=volumes,
            init=True,                        # NEW: lets SIGTERM reach the job
            labels={"miniflow": "1", **(labels or {})},         # NEW: find leftovers later
        )
        keep = False
        try:
            try:
                container.start()
            except APIError as e:
                return ContainerResult(127, "", str(e), False, False, container.id)

            timed_out, cancelled = self._wait(container, timeout, grace)

            container.reload()
            state = container.attrs["State"]
            stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")
            result = ContainerResult(
                exit_code=state["ExitCode"], stdout=stdout, stderr=stderr,
                oom_killed=state.get("OOMKilled", False), timed_out=timed_out,
                container_id=container.id, cancelled=cancelled)
            keep = self.retain          # evidence stays until the scheduler releases it
            return result
        finally:
            if not keep:
                container.remove(force=True)

    def release(self, container_id: str) -> None:
        """Delete a retained container. Called once its result is safely recorded."""
        try:
            self.client.containers.get(container_id).remove(force=True)
        except (NotFound, APIError):
            pass

class DockerJobExecutor:
    """Adapter: lets the scheduler run jobs through DockerExecutor."""

    def __init__(self, docker_executor: DockerExecutor | None = None,
                 mem_limit: str = "128m", workspace: str | None = None,
                 run_id: str | None = None, retain: bool = False) -> None:
        self.docker = docker_executor or DockerExecutor(workspace=workspace, retain=retain)
        self.mem_limit = mem_limit
        self.run_id = run_id

    def release(self, container_id: str) -> None:
        self.docker.release(container_id)

    def cancel_all(self) -> None:
        self.docker.cancel_all()

    def run(self, job_id: str, job: Job) -> JobResult:
        extra = ({"labels": {"miniflow.run": self.run_id, "miniflow.job": job_id}}
                 if self.run_id else {})
        try:
            r = self.docker.run(job.image, job.command, timeout=job.timeout,
                                mem_limit=self.mem_limit, grace=job.grace_period, **extra)
        except ImageNotApproved as e:
            return JobResult(False, stderr=str(e),
                             kind=FailureKind.STARTUP_ERROR, message=str(e))
        except (DockerException, RequestsConnectionError) as e:
            msg = f"Docker error: {e}"
            return JobResult(False, stderr=msg,
                             kind=FailureKind.STARTUP_ERROR, message=msg)

        # Order matters: a timeout kill also gives exit code 137
        kind = kind_for(r.exit_code, r.oom_killed, r.timed_out, r.cancelled)
        return JobResult(success=r.success, exit_code=r.exit_code, stdout=r.stdout,
                         stderr=r.stderr, kind=kind, message=r.reason,
                         container_id=r.container_id or None)

class DockerContainerLookup:
    """Lets recovery ask Docker what really happened."""

    def __init__(self, docker_executor: DockerExecutor | None = None) -> None:
        self.docker = docker_executor or DockerExecutor()

    def _info(self, c, timed_out: bool = False) -> ContainerInfo:
        c.reload()
        status = _STATUS.get(c.status, "running")
        info = ContainerInfo(c.id, status, timed_out=timed_out)
        if status == "exited":
            state = c.attrs["State"]
            info.exit_code = state["ExitCode"]
            info.oom_killed = state.get("OOMKilled", False)
            info.stdout = c.logs(stdout=True, stderr=False).decode(errors="replace")
            info.stderr = c.logs(stdout=False, stderr=True).decode(errors="replace")
        return info

    def find_all(self, run_id: str) -> dict[str, ContainerInfo]:
        found = self.docker.client.containers.list(
            all=True, filters={"label": f"miniflow.run={run_id}"})
        found.sort(key=lambda c: c.attrs["Created"])          # newest wins per job
        return {c.labels["miniflow.job"]: self._info(c) for c in found}

    def wait(self, info: ContainerInfo, timeout: float) -> ContainerInfo:
        c = self.docker.client.containers.get(info.container_id)
        timed_out, _ = self.docker._wait(c, timeout, grace=5)
        return self._info(c, timed_out=timed_out)

    def remove(self, container_id: str) -> None:
        self.docker.release(container_id)

if __name__ == "__main__":
    ex = DockerExecutor()
    r = ex.run("alpine:3.20", ["echo", "Hello from container"])
    print(r)