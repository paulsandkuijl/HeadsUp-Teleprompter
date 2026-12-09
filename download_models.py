"""Download the third-party speech and hand models used by HeadsUp.

The models are not part of this repository. They are downloaded from their
upstream providers and remain subject to those providers' terms.
"""

from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlretrieve
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ModelSpec:
    name: str
    url: str
    filename: str
    target: str
    archive: bool = True


MODELS = (
    ModelSpec(
        "Vosk small English",
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        "vosk-model-small-en-us-0.15.zip",
        "vosk-model-small-en-us-0.15",
    ),
    ModelSpec(
        "Vosk medium English",
        "https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip",
        "vosk-model-en-us-0.22-lgraph.zip",
        "vosk-model-en-us-0.22-lgraph",
    ),
    ModelSpec(
        "MediaPipe hand landmarker",
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task",
        "hand_landmarker.task",
        "hand_landmarker.task",
        archive=False,
    ),
)


def is_installed(root: Path, spec: ModelSpec) -> bool:
    """Return True when the model's expected files are present and non-empty."""
    target = Path(root) / spec.target
    if spec.archive:
        return (target / "am" / "final.mdl").is_file()
    return target.is_file() and target.stat().st_size > 0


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
    if is_installed(root, spec):
        return target

    temporary = root / f"{spec.filename}.download"
    if temporary.exists():
        temporary.unlink()
    try:
        retrieve(spec.url, temporary)
        if spec.archive:
            _extract_zip(temporary, root)
        else:
            temporary.replace(target)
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
