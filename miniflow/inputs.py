import json
from dataclasses import dataclass, field
from pathlib import Path

from .models import SAFE_FILENAME, InputSpec

MAX_TOTAL_CHARS = 5_000_000
MAX_TEXT_CHARS = 10_000


@dataclass
class Provided:
    """What the user supplied for one declared input."""
    files: list[tuple[str, str]] = field(default_factory=list)   # (original name, text content)
    text: str | None = None


@dataclass
class Resolved:
    files: dict[str, str] = field(default_factory=dict)          # final name -> content
    manifest: dict = field(default_factory=lambda: {"values": {}, "extras": []})


def _accepts(name: str, accept: list[str]) -> bool:
    return not accept or any(name.lower().endswith(a.lower()) for a in accept)


def _content_problems(label: str, name: str, content: str, accept: list[str]) -> list[str]:
    out = []
    if not _accepts(name, accept):
        out.append(f"{label}: '{name}' must be {' or '.join(accept)}")
    if "\x00" in content:
        out.append(f"{label}: '{name}' looks binary (only text files are supported)")
    elif not content.strip():
        out.append(f"{label}: '{name}' is empty")
    return out


def resolve_inputs(specs: dict[str, InputSpec], provided: dict[str, Provided],
                   extras: list[tuple[str, str]]) -> tuple[Resolved, list[str]]:
    """The ONE gate. Returns what to write, plus EVERY problem found."""
    problems: list[str] = []
    files: dict[str, str] = {}
    values: dict[str, dict] = {}
    owner: dict[str, str] = {}

    def claim(name: str, label: str) -> bool:
        if name.lower() in owner:
            problems.append(f"{label}: '{name}' is already used by {owner[name.lower()]}")
            return False
        owner[name.lower()] = label
        return True

    for pid in provided:
        if pid not in specs:
            problems.append(f"unknown input '{pid}'")

    for pid, spec in specs.items():
        p = provided.get(pid) or Provided()
        label = f"input '{pid}'"

        if spec.type == "text":
            value = p.text if p.text else spec.default
            if not value:
                if spec.required:
                    problems.append(f"{pid}: a value is required")
            elif len(value) > MAX_TEXT_CHARS:
                problems.append(f"{pid}: value is too long (max {MAX_TEXT_CHARS} characters)")
            elif "\x00" in value:
                problems.append(f"{pid}: value contains a NUL character")
            elif claim(f"{pid}.txt", label):
                files[f"{pid}.txt"] = value
                values[pid] = {"files": [], "text": value}
            continue

        if not p.files:
            if spec.required:
                what = (f"a file is required (saved as {spec.filename})" if spec.type == "file"
                        else "at least one file is required")
                problems.append(f"{pid}: {what}")
            continue

        if spec.type == "file":
            if len(p.files) != 1:
                problems.append(f"{pid}: expects exactly one file, got {len(p.files)}")
                continue
            name, content = p.files[0]
            bad = _content_problems(pid, name, content, spec.accept)
            problems += bad
            if not bad and claim(spec.filename, label):
                files[spec.filename] = content
                values[pid] = {"files": [spec.filename], "text": None}
            continue

        # type == "files"
        if len(p.files) > spec.max_files:
            problems.append(f"{pid}: at most {spec.max_files} files allowed, got {len(p.files)}")
            continue
        names = []
        for name, content in p.files:
            if not SAFE_FILENAME.match(name):
                problems.append(f"{pid}: '{name}' is not a safe file name "
                                "(letters, digits, '.', '_' and '-' only)")
                continue
            bad = _content_problems(pid, name, content, spec.accept)
            problems += bad
            if not bad and claim(name, label):
                files[name] = content
                names.append(name)
        if names:
            values[pid] = {"files": names, "text": None}

    extra_names = []
    for name, content in extras:
        if not SAFE_FILENAME.match(name):
            problems.append(f"additional file: '{name}' is not a safe file name")
        elif "\x00" in content:
            problems.append(f"additional file: '{name}' looks binary")
        elif not content.strip():                                   # NEW
            problems.append(f"additional file: '{name}' is empty")
        elif claim(name, "an additional file"):
            files[name] = content
            extra_names.append(name)

    if sum(len(c) for c in files.values()) > MAX_TOTAL_CHARS:
        problems.append("the files are larger than 5 MB in total")

    return Resolved(files, {"values": values, "extras": extra_names}), problems


# ---------- what a run keeps, so Re-run can reuse it ----------

def materialize_inputs(run_dir: Path, workspace: Path, resolved: Resolved) -> None:
    """Write files into the workspace and into runs/<id>/inputs/, plus a manifest."""
    inputs_dir = run_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    for name, content in resolved.files.items():
        if Path(name).name != name:                      # belt and braces
            raise ValueError(f"bad file name: {name}")
        data = content.encode("utf-8")
        (inputs_dir / name).write_bytes(data)
        (workspace / name).write_bytes(data)
    (run_dir / "inputs.json").write_text(json.dumps(resolved.manifest), encoding="utf-8")


def load_previous(run_dir: Path) -> tuple[dict[str, Provided], list[tuple[str, str]]]:
    """What an earlier run was given. Runs from before Phase 4.5 have no manifest,
    so all their files count as additional files."""
    inputs_dir = run_dir / "inputs"
    if not inputs_dir.is_dir():
        return {}, []

    def read(name: str) -> str | None:
        if Path(name).name != name or not (inputs_dir / name).is_file():
            return None
        return (inputs_dir / name).read_bytes().decode("utf-8", errors="replace")

    try:
        manifest = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    if manifest is None:
        return {}, [(p.name, read(p.name)) for p in sorted(inputs_dir.iterdir()) if p.is_file()]

    values: dict[str, Provided] = {}
    for pid, v in manifest.get("values", {}).items():
        if v.get("text") is not None:
            values[pid] = Provided(text=v["text"])
        else:
            loaded = [(n, read(n)) for n in v.get("files", [])]
            values[pid] = Provided(files=[(n, c) for n, c in loaded if c is not None])
    extras = [(n, c) for n in manifest.get("extras", []) if (c := read(n)) is not None]
    return values, extras


def merge_previous(specs, prev_values, prev_extras, values, extras):
    """New values replace old ones for the same input. Old values for inputs the
    workflow no longer declares are dropped. Additional files merge by name."""
    merged = {pid: v for pid, v in prev_values.items() if pid in specs}
    for pid, v in values.items():
        if v.files or v.text:
            merged[pid] = v
    by_name = dict(prev_extras)
    by_name.update(dict(extras))
    return merged, list(by_name.items())


def describe_previous(run_dir: Path) -> dict:
    """Light summary for the Re-run dialog: names and sizes, never contents."""
    values, extras = load_previous(run_dir)
    size = lambda c: len(c.encode("utf-8"))                      # noqa: E731
    return {
        "values": {pid: {"files": [{"name": n, "size": size(c)} for n, c in v.files],
                         "text": v.text} for pid, v in values.items()},
        "extras": [{"name": n, "size": size(c)} for n, c in extras],
    }