"""Download the third-party speech and hand models used by HeadsUp.

The models are not part of this repository. They are downloaded from their
upstream providers and remain subject to those providers' terms.
"""

import hashlib
import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlretrieve
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
MARKER_DIR = ".headsup_models"
VOSK_REQUIRED_FILES = (
    "am/final.mdl",
    "conf/model.conf",
    "graph/Gr.fst",
    "graph/HCLr.fst",
)


@dataclass(frozen=True)
class ModelSpec:
    name: str
    url: str
    filename: str
    target: str
    archive: bool = True
    sha256: str | None = None


MODELS = (
    ModelSpec(
        "Vosk small English",
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        "vosk-model-small-en-us-0.15.zip",
        "vosk-model-small-en-us-0.15",
        sha256="30F26242C4EB449F948E42CB302DD7A686CB29A3423A8367F99FF41780942498",
    ),
    ModelSpec(
        "Vosk medium English",
        "https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip",
        "vosk-model-en-us-0.22-lgraph.zip",
        "vosk-model-en-us-0.22-lgraph",
        sha256="D9838B4AAA82A75C4A17F5ACA300EACA129AAAB2A7CBF951BAFBB500EB9C4334",
    ),
    ModelSpec(
        "MediaPipe hand landmarker",
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task",
        "hand_landmarker.task",
        "hand_landmarker.task",
        archive=False,
        sha256="FBC2A30080C3C557093B5DDFC334698132EB341044CCEE322CCF8BCF3607CDE1",
    ),
)


def _marker_path(root: Path, spec: ModelSpec) -> Path:
    return Path(root) / MARKER_DIR / f"{spec.target}.json"


def _required_paths(root: Path, spec: ModelSpec) -> list[Path]:
    target = Path(root) / spec.target
    if spec.archive:
        return [target / relative for relative in VOSK_REQUIRED_FILES]
    return [target]


def _files_present(root: Path, spec: ModelSpec) -> bool:
    return all(path.is_file() and path.stat().st_size > 0
               for path in _required_paths(root, spec))


def write_install_marker(root: Path, spec: ModelSpec) -> Path:
    """Record a complete local install after verifying its required files."""
    if not _files_present(root, spec):
        raise RuntimeError(f"{spec.name} files are incomplete at {Path(root) / spec.target}")
    marker = _marker_path(root, spec)
    marker.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "name": spec.name,
        "url": spec.url,
        "sha256": spec.sha256,
        "files": {
            str(path.relative_to(root)): path.stat().st_size
            for path in _required_paths(root, spec)
        },
    }
    temporary = marker.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(marker)
    return marker


def is_installed(root: Path, spec: ModelSpec) -> bool:
    """Return True only for a complete install with a completion marker."""
    return _marker_path(root, spec).is_file() and _files_present(root, spec)


def _verify_download(path: Path, spec: ModelSpec) -> None:
    if not spec.sha256:
        return
    digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()
    if digest != spec.sha256.upper():
        raise ValueError(f"{spec.name} failed SHA-256 verification")


def _extract_zip(archive: Path, destination: Path) -> None:
    """Extract a ZIP while refusing paths outside the destination."""
    destination = destination.resolve()
    with ZipFile(archive) as bundle:
        for member in bundle.namelist():
            target = (destination / member).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"unsafe path in model archive: {member}")
        bundle.extractall(destination)


def download_model(
    spec: ModelSpec,
    root: Path = ROOT,
    retrieve=urlretrieve,
) -> Path:
    """Install one model if needed and return its target path."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    target = root / spec.target
    temporary = root / f"{spec.filename}.download"

    # Remove interrupted downloads even when the model itself is complete.
    if temporary.exists():
        temporary.unlink()
    if is_installed(root, spec):
        return target

    try:
        retrieve(spec.url, temporary)
        _verify_download(temporary, spec)
        if spec.archive:
            staging = Path(tempfile.mkdtemp(prefix=".headsup_extract_", dir=root))
            try:
                _extract_zip(temporary, staging)
                extracted = staging / spec.target
                if not extracted.is_dir():
                    raise RuntimeError(f"{spec.name} archive has no {spec.target} folder")
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                shutil.move(str(extracted), str(target))
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        else:
            temporary.replace(target)
        if not _files_present(root, spec):
            raise RuntimeError(f"{spec.name} did not install correctly at {target}")
        write_install_marker(root, spec)
    finally:
        if temporary.exists():
            temporary.unlink()

    if not is_installed(root, spec):
        raise RuntimeError(f"{spec.name} did not install correctly at {target}")
    return target


def main() -> None:
    """Download every model that is not already installed."""
    for spec in MODELS:
        if is_installed(ROOT, spec):
            print(f"Already installed: {spec.name} -> {ROOT / spec.target}")
            continue
        print(f"Downloading {spec.name} from {spec.url}")
        target = download_model(spec)
        print(f"Installed: {target}")


if __name__ == "__main__":
    main()
