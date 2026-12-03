from dataclasses import dataclass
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

APPROVED_PREFIXES = ("miniflow-",)
APPROVED_IMAGES = {"alpine:3.20", "python:3.12-slim"}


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
        workspace: str | None = None) -> None:
        self.approved_images = approved_images or APPROVED_IMAGES
        self.workspace = workspace
        self._client = None
        self._client_lock = threading.Lock()
        self._image_lock = threading.Lock()
        self._cancel = threading.Event()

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

    def run(self, image: str, command: list[str], timeout: int = 60,
            mem_limit: str = "128m", grace: int = 5) -> ContainerResult:
        if image not in self.approved_images and not image.startswith(APPROVED_PREFIXES):
            raise ImageNotApproved(f"Image '{image}' is not approved")

        if self._cancel.is_set():            # cancelled before we even started
            return ContainerResult(-1, "", "", False, False, "", cancelled=True)

        self._ensure_image(image)

        volumes = {}
        if self.workspace:
            host_dir = str(Path(self.workspace).resolve())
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
            labels={"miniflow": "1"},         # NEW: find leftovers later
        )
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
            return ContainerResult(
                exit_code=state["ExitCode"],
                stdout=stdout,
                stderr=stderr,
                oom_killed=state.get("OOMKilled", False),
                timed_out=timed_out,
                container_id=container.id,
                cancelled=cancelled,
            )
        finally:
            container.remove(force=True)      # ALWAYS clean up

class DockerJobExecutor:
    """Adapter: lets the scheduler run jobs through DockerExecutor."""

    def __init__(self, docker_executor: DockerExecutor | None = None,
                mem_limit: str = "128m", workspace: str | None = None) -> None:
        self.docker = docker_executor or DockerExecutor(workspace=workspace)
        self.mem_limit = mem_limit

    def cancel_all(self) -> None:
        self.docker.cancel_all()

    def run(self, job_id: str, job: Job) -> JobResult:
        try:
            r = self.docker.run(
                job.image, job.command,
                timeout=job.timeout, mem_limit=self.mem_limit,grace=job.grace_period,
            )
        except ImageNotApproved as e:
            return JobResult(False, stderr=str(e),
                             kind=FailureKind.STARTUP_ERROR, message=str(e))
        except (DockerException, RequestsConnectionError) as e:
            msg = f"Docker error: {e}"
            return JobResult(False, stderr=msg,
                             kind=FailureKind.STARTUP_ERROR, message=msg)

        # Order matters: a timeout kill also gives exit code 137
        if r.timed_out:
            kind = FailureKind.TIMEOUT
        elif r.cancelled:
            kind = FailureKind.CANCELLED
        elif r.oom_killed:
            kind = FailureKind.OOM
        elif r.exit_code != 0:
            kind = FailureKind.EXIT_CODE
        else:
            kind = FailureKind.NONE

        return JobResult(
            success=r.success,
            exit_code=r.exit_code,
            stdout=r.stdout,
            stderr=r.stderr,
            kind=kind,
            message=r.reason,
        )

if __name__ == "__main__":
    ex = DockerExecutor()
    r = ex.run("alpine:3.20", ["echo", "Hello from container"])
    print(r)