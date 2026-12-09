# Contributing to HeadsUp - Teleprompter

Thanks for helping improve HeadsUp.

## Development setup

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe download_models.py
```

Run the tests with:

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Guidelines

- Keep speech, camera and script processing local. Do not add telemetry or a runtime
  cloud dependency.
- Do not commit Vosk/MediaPipe model files, logs, caches or personal scripts.
- Add or update tests for behavior changes and run the full suite before opening a pull
  request.
- Keep the UI usable with microphone and camera disabled.
- Third-party models are downloaded from their upstream sources; do not relicense them.
