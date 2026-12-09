# HeadsUp - Teleprompter

An offline, voice- and gesture-following teleprompter for Windows. Load your own script,
start the countdown, and read while the current word is highlighted and the text scrolls.
Speech recognition, hand tracking and your script stay on your machine.

## Features

- Voice-following with offline Vosk speech recognition.
- Optional hand gestures using a local MediaPipe model.
- 3-2-1-GO countdown, play/pause, rewind, manual scrolling and font sizing.
- Script loading through a file picker or command-line argument.
- Microphone and camera selectors, with both optional.
- No account, telemetry, cloud recognition or runtime network requirement.

## Requirements

- Windows 10 or 11.
- Python 3.11 with Tkinter. Python 3.11 is the tested version.
- A microphone for voice following.
- An optional webcam for gestures. A separate webcam from the recording camera is best.

## Install

Clone the repository, then install the Python dependencies and third-party models:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe download_models.py
```

The model downloader is idempotent: rerun it safely if setup is interrupted. It downloads
about 180 MB from the upstream providers. The models are not stored in this repository.
Downloads are SHA-256 verified, extracted only into their model folders, and marked complete
only after all required files are present. A partial or interrupted install is therefore
repaired by rerunning the downloader.

Gesture control stays disabled until the hand model is installed; the app does not download
it in the background.

## Run

Double-click `Start HeadsUp.cmd`, or run:

```bat
.venv\Scripts\pythonw.exe teleprompter.py "C:\path\to\your\script.md"
```

Omit the script path to open the file picker. You can also use **Open Script** in the app.
The file is read at launch and is never copied or modified.

Startup errors are written to `teleprompter_error.log` beside the app.

## Script format

HeadsUp reads the narration between `## Script` and `## Graphics notes` markers:

```markdown
## Script

### opening

Welcome to my presentation.

### main

The next section goes here.

## Graphics notes

Notes here are not spoken.
```

`###` section names are used for the section header. `*Footage:*` lines and other material
outside the Script/Graphics notes range are ignored. Scripts must contain at least one
narration word. `.md`, `.markdown` and `.txt` files are supported.

## Controls

- **Open Script** — load another script. If loading fails, the current script stays in place.
- **Start / Pause** — first press plays 3-2-1-GO, then starts following. Space also toggles.
- **Rewind** — return to the first word and ignore recognition for two seconds. Home also
  rewinds.
- **Mic** — toggle voice recognition. **Mic in** selects the input device.
- **Model** — `small` is faster; `medium` is more accurate. Changing it restarts the listener.
- **Cam** — gesture camera index, or `none` to disable gestures and camera processing.
- **Text / Follow / Fallback** — font size, voice-follow smoothing, and the speed used while
  searching for a match.
- **Mouse wheel** — scroll manually; voice following resumes from the new position.
- `+` / `-` — change text size.

The active word stays near the second line from the top. Silence holds the text still.

## Gestures

Hold each gesture for three camera frames:

- **Pointing up:** hold the index finger up with the other fingers folded; the thumb may be
  out or tucked. Rewind is smooth while held; release to stop. The matcher follows the new
  position, and a lost camera stops the rewind within 0.5 s. Rewind also works while paused.
- **Open palm:** pause.
- **Closed fist:** resume.

Keep your whole hand visible, palm toward the camera, with even lighting. Camera startup can
take about ten seconds while the hand model loads.

## Tests

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Privacy and security

HeadsUp does not upload audio, video, scripts or telemetry. Speech recognition and hand
tracking run locally. The only network operation is the explicit model download during
setup. Review the upstream model terms before use.

## Models and third-party terms

The code in this repository is MIT-licensed. The models are third-party works downloaded
from their providers:

- Vosk small English: https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
- Vosk medium English: https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip
- MediaPipe hand landmarker: https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task

See [Vosk models](https://alphacephei.com/vosk/models) and the MediaPipe model documentation
for their licenses and usage terms. Do not commit the downloaded models to this repository.

## Troubleshooting

- **Nothing happens on launch:** run `teleprompter.py` with `python.exe` to see console output,
  and check `teleprompter_error.log`.
- **No speech following:** check Windows input mute/volume and select the correct **Mic in**
  device. Speak after the countdown reaches GO.
- **No gesture response:** check the camera preview and **Cam** index, keep the whole hand in
  frame, and use good lighting.
- **Models missing:** rerun `python download_models.py`.

## License

MIT for the project code. See `LICENSE`. Third-party models are not covered by that license.
