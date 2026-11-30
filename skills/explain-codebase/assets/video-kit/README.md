# Video kit

Everything needed to turn an explanation into a narrated, 3Blue1Brown-style video: an offline neural voice ([Kokoro](https://github.com/thewh1teagle/kokoro-onnx)), animations drawn with [Manim](https://www.manim.community/) and synced to each sentence, real code shown with highlighting, chapter markers, subtitles and consistent loudness.

Copy this folder next to the explanation (for example `<repo>-explained/video/`), then replace `narration.py` and `scenes.py` with the real content. The skill's `references/video.md` explains how to write the script and design scenes.

| File | Role | You edit it? |
|---|---|---|
| `narration.py` | The script and settings: title, voice, chapters, the spine, every narration segment, pronunciation fixes | yes |
| `scenes.py` | One Manim scene per chapter (split into several files if it grows) | yes |
| `explainer.py` | Theme, text helpers, `CodePanel`, `src()`, `NScene` (`say`, `at`, `left`, `chapter`, `where`, `move_here`) | no |
| `speech.py` | Sentence splitting, spoken rewrites, captions, chapter metadata (pure Python) | no |
| `tts.py` | Voices the narration and records when every sentence starts | no |
| `render.py` | Renders scenes in parallel with Manim | no |
| `build.py` | Joins scenes into the final MP4 and writes `.srt`, `CHAPTERS.md`, `SCRIPT.md` | no |
| `qa.py` | Contact sheets, a speech-recognition pronunciation check, and a probe of the final file | no |

## Quick start

Python 3.12 in a virtual environment:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
python tts.py --download          # the voice model, ~340 MB, once
```

On Linux, Manim may need system libraries first (`libcairo2-dev libpango1.0-dev` on Debian/Ubuntu); see the [Manim install guide](https://docs.manim.community/en/stable/installation.html).

Then, from this folder:

```bash
python tts.py                     # narration -> work/audio (+ sentence timings)
python render.py -q l             # fast low-quality render of every scene
python qa.py sheets               # contact sheets in work/sheets: look at every one
python render.py -q h             # final 1080p render
python build.py -o ../video.mp4   # the video, plus .srt, CHAPTERS.md and SCRIPT.md beside it
python qa.py probe ../video.mp4   # streams, chapters, loudness
```

The starter content renders a 1-minute video about how this kit works: run it once to check the setup before writing your own.

Re-running is cheap: `tts.py` only re-voices segments whose text changed (`--only KEY` forces one), and `render.py S01_Sync` renders a single scene.

## Settings

| Setting | Where | Default |
|---|---|---|
| Voice and speed | `VOICE`, `SPEED` in `narration.py`, or `tts.py --voice --speed` | `af_heart`, `0.86` |
| Code to quote | `REPO` in `narration.py` (relative to this folder) | `.` |
| Work folder (audio, renders, logs) | environment variable `VIDEO_WORK` | `work/` here |
| Voice model folder | `tts.py --kokoro DIR` or `KOKORO_DIR` | `kokoro/` here |
| Fonts | `VIDEO_SERIF`, `VIDEO_MONO`, `VIDEO_SYMBOL` | per OS (Palatino/Consolas on Windows, Palatino/Menlo on macOS, DejaVu on Linux) |

## Licences

Manim is MIT-licensed; the Kokoro model and kokoro-onnx are Apache-2.0. The voice runs fully offline.
