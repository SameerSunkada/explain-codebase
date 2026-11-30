"""Join rendered scenes into the final video, with chapters, soft subtitles and steady loudness.

usage: python build.py [-q l|m|h] [-o OUT.mp4] [--docs DIR]

Reads ``narration.py`` (TITLE, CHAPTERS, SCENES), the voice timings from ``tts.py`` and the
scene timings that each rendered scene writes. Produces:

* OUT.mp4: H.264 video copied from the scenes, AAC audio normalised to -16 LUFS (the usual
  target for online video), an English subtitle track (off by default) and chapter markers;
* in --docs (default: beside OUT): OUT's name with .srt, CHAPTERS.md and SCRIPT.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import narration  # noqa: E402 - the project's narration lives beside this file
from render import QUALITIES  # noqa: E402
from speech import Caption, captions_for_segment, ffmetadata, mmss, sentences, shown, srt  # noqa: E402

logger = logging.getLogger(__name__)

LOUDNESS_FILTER = "loudnorm=I=-16:TP=-1.5:LRA=11"
DURATION = re.compile(r"Duration: (\d+):(\d+):([\d.]+)")


def ffmpeg() -> str:
    """Path to an ffmpeg binary (bundled with imageio-ffmpeg, so nothing else to install)."""
    import imageio_ffmpeg

    return str(imageio_ffmpeg.get_ffmpeg_exe())


def media_duration(ff: str, path: Path) -> float:
    """Length of a media file in seconds, read from ffmpeg's header dump."""
    probe = subprocess.run(
        [ff, "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    match = DURATION.search(probe.stderr)
    if match is None:
        raise RuntimeError(f"cannot read the duration of {path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def build(quality: str, out: Path, docs: Path, work: Path) -> None:
    """Assemble the video and write the subtitle, chapter and script files."""
    ff = ffmpeg()
    folder = QUALITIES[quality][0]
    meta = json.loads((work / "audio" / "durations.json").read_text(encoding="utf-8"))
    offset = 0.0
    captions: list[Caption] = []
    chapters: list[tuple[float, str]] = []
    clips: list[Path] = []
    for scene, file, title in narration.CHAPTERS:
        clip = work / "media" / "videos" / Path(file).stem / folder / f"{scene}.mp4"
        timing = work / "timing" / f"{scene}.json"
        if not clip.exists() or not timing.exists():
            raise FileNotFoundError(
                f"{scene} is not rendered at quality {quality!r}: run render.py"
            )
        chapters.append((offset, title))
        for key, start, _duration in json.loads(timing.read_text(encoding="utf-8"))["marks"]:
            segment = meta[key]
            captions += captions_for_segment(
                segment["text"], segment["starts"], segment["ends"], offset + start
            )
        clips.append(clip)
        offset += media_duration(ff, clip)

    out.parent.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)
    listing = out.with_suffix(".concat.txt")
    listing.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    subtitles = docs / out.with_suffix(".srt").name
    subtitles.write_text(srt(captions), encoding="utf-8")
    metadata = out.with_suffix(".chapters.txt")
    title = getattr(narration, "TITLE", out.stem)
    metadata.write_text(ffmetadata(title, chapters, offset), encoding="utf-8")
    try:
        subprocess.run(
            [
                ff,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-i",
                str(subtitles),
                "-i",
                str(metadata),
                "-map",
                "0:v",
                "-map",
                "0:a",
                "-map",
                "1:s",
                "-map_metadata",
                "2",
                "-map_chapters",
                "2",
                "-c:v",
                "copy",
                "-af",
                LOUDNESS_FILTER,
                "-ar",
                "48000",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-c:s",
                "mov_text",
                "-metadata:s:s:0",
                "language=eng",
                "-disposition:s:0",
                "0",
                "-movflags",
                "+faststart",
                str(out),
            ],
            check=True,
        )
    finally:
        listing.unlink(missing_ok=True)
        metadata.unlink(missing_ok=True)

    (docs / "CHAPTERS.md").write_text(
        "# Chapters\n\n" + "\n".join(f"- `{mmss(t)}` {name}" for t, name in chapters) + "\n",
        encoding="utf-8",
    )
    script = [
        f"# {title}: the narration\n",
        "The full voice-over, chapter by chapter. Timestamps match the video.\n",
    ]
    for (start, name), (scene, _file, _title) in zip(chapters, narration.CHAPTERS, strict=True):
        script.append(f"\n## {name}  ·  `{mmss(start)}`\n")
        script += [
            " ".join(shown(s) for s in sentences(text)) + "\n"
            for _key, text in narration.SCENES[scene]
        ]
    (docs / "SCRIPT.md").write_text("\n".join(script), encoding="utf-8")
    logger.info(
        "wrote %s (%.1f min, %d subtitle cards, %d chapters)",
        out,
        offset / 60,
        len(captions),
        len(chapters),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Assemble the final video.")
    parser.add_argument("-q", "--quality", choices=sorted(QUALITIES), default="h")
    parser.add_argument("-o", "--out", type=Path, help="output .mp4 (default: <TITLE>.mp4 here)")
    parser.add_argument(
        "--docs", type=Path, help="folder for .srt, CHAPTERS.md, SCRIPT.md (default: beside OUT)"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    work = Path(os.environ.get("VIDEO_WORK", HERE / "work"))
    default_name = (
        re.sub(r"[^\w.-]+", "-", getattr(narration, "TITLE", "explainer")).strip("-") + ".mp4"
    )
    out = (args.out or HERE / default_name).resolve()
    build(args.quality, out, (args.docs or out.parent).resolve(), work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
