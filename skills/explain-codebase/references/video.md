# The narrated video (optional)

How to turn the explanation into a 3Blue1Brown-style video: an unhurried, teacher-like voice, animations that appear exactly as the words reach them, real code highlighted line by line, chapters and subtitles. Make it only when the user has said yes.

## Contents

- [Ask first](#ask-first)
- [What the video is](#what-the-video-is)
- [Set up the kit](#set-up-the-kit)
- [Write the narration](#write-the-narration)
- [Design the scenes](#design-the-scenes)
- [The kit's API](#the-kits-api)
- [Render, look, listen, fix](#render-look-listen-fix)
- [Deliver](#deliver)
- [Troubleshooting](#troubleshooting)

## Ask first

A video is a large extra: Python packages (about 1 GB with their dependencies), a 340 MB offline voice model, and rendering that runs for a long time (roughly an hour or more for a 30–40 minute video on a laptop). So offer it, explain the cost, and wait for a clear yes before installing or downloading anything. Ask everything in one message, with defaults:

> I can also make a narrated, 3Blue1Brown-style video of this explanation: animated diagrams, the real code highlighted as it's discussed, chapters and subtitles, with an offline voice. It needs about 1.3 GB of downloads (Manim, a voice model) and a long render. Want it? If yes:
> - **Length:** short (8–12 min: the big picture, the spine, the 2–3 key parts) or full (one chapter per section, usually 25–45 min)? Default: short.
> - **Voice:** female or male, American or British? Default: American female (`af_heart`).

If the environment can't run long jobs or install packages, offer to write `narration.py` and the scenes so the user can render them, with the commands to run.

## What the video is

The same story as `DETAILED_EXPLANATION.md`, told aloud, one chapter per section:

1. **Cold open (≈1 min):** a concrete, high-stakes moment from the worked example, posed as a question ("You typed one word, and ten thousand notes became three. How?"), then a promise of what the viewer will understand by the end.
2. **The problem**, from zero, with one simple picture.
3. **The big picture and the spine:** the components, then the one function shown in full, layer by layer.
4. **One chapter per component**, each in the five beats: question → intuition → idea → real code → handoff. Each opens with the spine and "you are here".
5. **Flows, decisions, honest numbers**, as the depth requires.
6. **The worked example replayed** through the spine, layer by layer: the payoff.
7. **Key concepts:** a map of what to learn next, pointing to the study guide.

The short version keeps 1, 3, the two or three most important parts of 4, and 6.

## Set up the kit

1. Copy `assets/video-kit/` (in this skill's folder) to `<output-folder>/video/`.
2. Create a Python 3.12 virtual environment there and install (after the user's yes):
   ```
   pip install -r requirements.txt
   python -m spacy download en_core_web_sm
   python tts.py --download
   ```
3. Smoke-test with the starter content: `python tts.py`, `python render.py -q l`, `python build.py -q l -o work/smoke.mp4`. It makes a one-minute video about the kit itself. Fixing setup problems now is far cheaper than after writing 40 minutes of scenes.
4. Set `REPO` in `narration.py` to the repository's path relative to `video/`, so `src()` quotes real code.

## Write the narration

`narration.py` holds everything: `TITLE`, `VOICE`, `SPEED`, `CHAPTERS` (scene, file, title), `SPINE` (the condensed spine and its layers), `SCENES` (scene → segments of `(key, text)`), `SPOKEN` and `LEXICON`.

**Write for the ear.** The voice reads exactly what is written, and listeners can't re-read.

- Short sentences, plain words, contractions, "you". One idea per sentence.
- Sound like a teacher talking a friend through it, not a lecture: "Here's the trick." "Notice what we didn't need." "Hold on to that number." Ask the question before answering it.
- Introduce the intuition before the name: describe what dropout *does*, then say "this is called dropout".
- Signpost: "First…", "Now the interesting part.", "Back to our function."
- Round numbers when speaking ("about four tenths of a second"); show the exact value on screen.
- Never put symbols or raw identifiers in the narration (`→`, `%`, `/`, `rebuild_search_index`). Say them in words ("rebuild search index") and show the identifier on screen.
- End a sentence with `~` to add a beat after a question or a key point.

**Pace.** At the default speed (0.86) the voice speaks about 155 words a minute. Estimate a chapter's length with `speech.estimate_minutes(texts)` before voicing it. If the video is too long, cut sentences; don't raise the speed above about 0.95, which starts to sound rushed.

**Segments and sentences drive the animation.** A segment (`("p3", "…")`) is one screen's worth of narration, usually 2–6 sentences. Each sentence is one visual beat: the scene calls `self.at(i)` to act when sentence `i` starts. Write the narration and plan the visuals together, sentence by sentence.

**Pronunciation.** Kokoro reads most English well, but not acronyms, product names, years, versions or non-English names:

- `SPOKEN` respells for the voice only (subtitles keep the original): `("FastAPI", "Fast A P I")`, `("2025", "twenty twenty-five")`, `("Qdrant", "Quadrant")`, `("gRPC", "G R P C")`. Matching is by whole word, longest first. Decimals are read digit by digit automatically ("0.771" → "point seven seven one").
- `LEXICON` sets phonemes (misaki IPA) for names that respelling can't fix: `{"Dijkstra": "dˈaɪkstɹə"}`. `work/audio/phonemes.json` shows what the voice was given for every sentence.
- Then check by listening, and with `qa.py asr` (below).

## Design the scenes

Principles that make this style work:

1. **One idea on screen at a time.** Clear the stage between ideas (`self.clear_all()` or fade out what's done).
2. **Reveal as the voice names it.** Each object appears on the sentence that mentions it (`self.at(i)`), never before.
3. **Transform rather than cut.** Move, scale and recolour existing objects to show how things relate; the eye follows motion.
4. **Colour means something, consistently.** Give each component one accent colour (`ACCENTS`) and keep it for the whole video.
5. **Show, then label, briefly.** Labels of a few words; never paragraphs on screen. Text size at least 20 (body 26–34, titles 40–56) so it reads on a phone.
6. **Concrete first.** A real number, a real record, a tiny diagram. Mark made-up data with `illustrative(mobject)`.
7. **Real code, synced.** Quote the same lines as `DETAILED_EXPLANATION.md` with `src(path, (first, last))` (or `find_line` to locate them), and move the highlight as the narration reaches each line: `panel.focus(panel.find("needle"))`.
8. **Always know where you are.** Open each component chapter with `self.where(layer)`; walk a flow with `self.move_here(here, next_layer)`.
9. **Frame each chapter.** `question_card` at the start, `takeaway` at the end.
10. **Motion with a purpose.** Keep each animation shorter than its sentence; use `run_time=self.left()` to fill exactly to the next sentence. Leave a still moment after a key point.

**Layout.** The frame is about 14.2 × 8 units; keep content inside about 12.6 × 6.6 (`fit(mobject)` shrinks to fit). The most common defects are labels overlapping other objects, text running off the frame, and code panels covering labels: check positions against neighbours (`next_to`, `align_to`) rather than absolute coordinates where possible.

A component chapter usually looks like this:

```python
class S05_Cache(NScene):
    def construct(self):
        self.chapter(5, "The cache", ORANGE, kicker="why the second request is fast")
        with self.say("c1"):  # "Where are we? ..."
            here = self.where("cache", color=ORANGE)
        with self.say("c2"):  # the question, then the intuition
            self.play(FadeOut(here), FadeIn(question_card("Why is the second request fast?")))
            ...
        rows = src("app/cache.py", (40, 58))  # the same excerpt as the documents
        panel = CodePanel(rows, "app/cache.py  ·  get_or_compute", max_width=11.5)
        with self.say("c3"):  # the idea, in the code
            self.play(FadeIn(panel))
            self.at(1)
            self.play(panel.focus(panel.find("if key in self._store")))
            ...
        with self.say("c4"):  # the handoff and takeaway
            self.play(FadeOut(panel), FadeIn(takeaway("The cache trades memory for repeat speed.")))
        self.clear_all()
```

## The kit's API

| Name | What it does |
|---|---|
| `T(text, size, color)`, `C(text, size, color)` | Serif text (with a symbol-font fallback for arrows and ticks); monospaced text |
| `labeled_box`, `box`, `arrow`, `window` | Building blocks for diagrams |
| `question_card(text)`, `takeaway(text)`, `chapter_card(…)` | Chapter framing |
| `illustrative(mobject)`, `fit(mobject)`, `histogram(values, axes, bins)` | Honesty tag, keep-in-frame, quick distributions |
| `src(path, (a, b), …)`, `find_line(path, needle)` | Real lines from `REPO`, with `...` between ranges |
| `CodePanel(rows, caption)` | Highlighted code window; `.focus(i, j)`, `.unfocus()`, `.find(needle)` |
| `spine_panel()` | The spine from `narration.SPINE` |
| `NScene.say(key)` | Context manager: plays a segment, then waits for it to end |
| `NScene.at(i)`, `NScene.left(i)` | Wait for sentence `i`; seconds left until it |
| `NScene.chapter(n, title, color, kicker)` | Animated chapter title card |
| `NScene.where(layer)`, `NScene.move_here(here, layer)` | "You are here" on the spine |
| Palette | `BG INK DIM FAINT BLUE TEAL GREEN YELLOW GOLD ORANGE RED PINK PURPLE PANEL`, `ACCENTS` |

All of Manim (`FadeIn`, `Transform`, `VGroup`, `Axes`, …) is available too. Avoid `Tex` and `MathTex`, which need a LaTeX installation; write formulas as text (`T("score = α·E + (1−α)·P10")`).

## Render, look, listen, fix

1. `python tts.py` voices the narration (only changed segments, after the first run).
2. `python render.py -q l` renders every scene at low quality, in parallel. `render.py S05_Cache` renders one.
3. **Look.** `python qa.py sheets` writes contact sheets (a frame every few seconds) to `work/sheets/`. Open every one and check for: overlapping or cut-off text, labels hidden behind panels, empty boxes where a glyph is missing, objects left over from an earlier segment, blank screens longer than a couple of seconds, text too small to read. Fix, re-render only the affected scenes, look again.
4. **Listen.** `python qa.py asr` (needs `pip install faster-whisper`) transcribes every segment and flags the ones that differ from the script. Listen to each flagged segment; fix real mispronunciations with `SPOKEN` or `LEXICON`, run `python tts.py --only KEY`, and re-render the scenes that use those keys (timings change). The recogniser also mishears some correct short words; judge by ear.
5. `python render.py -q h` renders the final 1080p version.
6. `python build.py -o <output>/video/<name>.mp4` assembles it and writes `.srt`, `CHAPTERS.md` and `SCRIPT.md` beside it.
7. `python qa.py probe <the mp4>` should show an H.264 1080p30 video stream, AAC 48 kHz audio, a `mov_text` subtitle stream, one chapter per scene, and mean volume around −20 dB with a peak near −1.5 dB.

Watch the start, a middle chapter and the end with sound before calling it done, and say in the report which parts were watched.

## Deliver

- The MP4 (chapters and soft English subtitles inside), its `.srt`, `CHAPTERS.md` (timestamps) and `SCRIPT.md` (the full narration).
- Link the video from the explanation's `README.md`, with the chapter table mapping timestamps to sections of `DETAILED_EXPLANATION.md`.
- Keep the kit files, `narration.py` and the scenes beside it, so the video can be rebuilt when the code changes; leave `work/` and `kokoro/` out of version control (the kit's `.gitignore` does this).

## Troubleshooting

| Symptom | Fix |
|---|---|
| Empty boxes instead of characters | The font lacks the glyph: use words instead, or set `VIDEO_SYMBOL` to a font that has it |
| A scene fails only when rendering in parallel (`PermissionError` in the text cache) | `render.py` retries failures one at a time; if it persists, use `-j 1` |
| Paths too long on Windows | Point `VIDEO_WORK` at a short folder such as `C:\v\work` |
| Visuals drift from the voice after editing narration | Timings changed: re-run `tts.py`, then re-render every scene that uses the edited keys |
| A word is still mispronounced after respelling | Use `LEXICON` with phonemes; compare with neighbouring words in `work/audio/phonemes.json` |
| The narration sounds rushed or robotic | Lower `SPEED` (0.82–0.9), shorten sentences, add `~` beats after questions and key points |
| The video is too long | Cut segments in `narration.py`; don't speed the voice up |
| `pip install manim` fails on Linux | Install the system libraries in the Manim installation guide (cairo, pango), then retry |
