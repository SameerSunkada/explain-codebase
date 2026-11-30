"""Quality checks for the video: look at it, listen to it, and inspect the final file.

usage:
  python qa.py sheets [-q l] [--every 4] [SCENE ...]   contact sheets to review layout
  python qa.py asr [--model small.en] [KEY ...]        transcribe narration, flag mispronunciations
  python qa.py probe VIDEO.mp4                         streams, chapters and loudness

``sheets`` writes 4x4 grids of frames (one every N seconds) to <VIDEO_WORK>/sheets: look at
every one for overlapping or cut-off text, empty screens and missing glyphs (boxes).

``asr`` needs faster-whisper (optional; ~500 MB with its model). It transcribes each segment's
audio and compares the words with the script. A low score usually means a name or acronym the
voice says wrongly: fix it with narration.SPOKEN (respelling) or narration.LEXICON (phonemes),
re-run tts.py --only KEY, and check again. Some short words are misheard by the recogniser even
when the voice is right; judge by listening.
"""

from __future__ import annotations

import argparse
import difflib
import json
import logging
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import narration  # noqa: E402 - the project's narration lives beside this file
from build import ffmpeg  # noqa: E402
from render import QUALITIES  # noqa: E402
from speech import normalized_words, sentences, spoken  # noqa: E402

logger = logging.getLogger(__name__)

WHISPER_RATE = 16_000
# Below this word-level similarity a segment is worth listening to again.
ASR_FLAG_BELOW = 0.92


def similarity(script: str, heard: str) -> tuple[float, list[str]]:
    """Word-level similarity (0..1) between script and transcript, and the differing words."""
    a, b = normalized_words(script), normalized_words(heard)
    matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    diffs = [
        f"{' '.join(a[i1:i2]) or '∅'} → {' '.join(b[j1:j2]) or '∅'}"
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    ]
    return matcher.ratio(), diffs


def sheets(scenes: Sequence[str], quality: str, every: float, work: Path) -> None:
    ff = ffmpeg()
    folder = QUALITIES[quality][0]
    out = work / "sheets"
    out.mkdir(parents=True, exist_ok=True)
    chosen = [c for c in narration.CHAPTERS if not scenes or c[0] in scenes]
    for scene, file, _title in chosen:
        clip = work / "media" / "videos" / Path(file).stem / folder / f"{scene}.mp4"
        if not clip.exists():
            logger.warning("skipping %s: not rendered at %s", scene, folder)
            continue
        for old in out.glob(f"{scene}_*.png"):
            old.unlink()
        subprocess.run(
            [
                ff,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(clip),
                "-vf",
                f"fps=1/{every},scale=480:-1,tile=4x4:padding=4:color=white",
                str(out / f"{scene}_%d.png"),
            ],
            check=True,
        )
        for sheet in sorted(out.glob(f"{scene}_*.png")):
            logger.info("%s", sheet)


def asr(keys: Sequence[str], model_name: str, work: Path) -> None:
    import numpy as np
    import soundfile as sf
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    rewrites = getattr(narration, "SPOKEN", ())
    report: dict[str, dict[str, object]] = {}
    flagged = 0
    for segments in narration.SCENES.values():
        for key, text in segments:
            if keys and key not in keys:
                continue
            audio, rate = sf.read(work / "audio" / f"{key}.wav", dtype="float32")
            # Resample with numpy rather than through PyAV, whose decoder options vary by version.
            positions = np.linspace(0, len(audio) - 1, int(len(audio) * WHISPER_RATE / rate))
            audio16 = np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
            heard = " ".join(
                s.text for s in model.transcribe(audio16, language="en", beam_size=5)[0]
            )
            script = " ".join(spoken(s, rewrites, read_decimals=False) for s in sentences(text))
            score, diffs = similarity(script, heard)
            report[key] = {"score": round(score, 3), "heard": heard.strip(), "diffs": diffs}
            if score < ASR_FLAG_BELOW:
                flagged += 1
                logger.info("%-8s %.2f  %s", key, score, "; ".join(diffs[:6]))
    path = work / "asr_report.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    logger.info("checked %d segments, %d flagged; full report: %s", len(report), flagged, path)


def probe(video: Path) -> None:
    ff = ffmpeg()
    header = subprocess.run(
        [ff, "-hide_banner", "-i", str(video)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    for line in header.stderr.splitlines():
        if any(k in line for k in ("Duration", "Stream", "Chapter", "title")):
            logger.info("%s", line.strip())
    level = subprocess.run(
        [
            ff,
            "-hide_banner",
            "-i",
            str(video),
            "-map",
            "0:a",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    for line in level.stderr.splitlines():
        if "mean_volume" in line or "max_volume" in line:
            logger.info("%s", line.split("]")[-1].strip())
    logger.info("size: %.1f MB", video.stat().st_size / 1e6)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Video quality checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_sheets = sub.add_parser("sheets", help="contact sheets of rendered scenes")
    p_sheets.add_argument("scenes", nargs="*")
    p_sheets.add_argument("-q", "--quality", choices=sorted(QUALITIES), default="l")
    p_sheets.add_argument("--every", type=float, default=4.0, help="seconds between frames")
    p_asr = sub.add_parser("asr", help="transcribe narration and compare with the script")
    p_asr.add_argument("keys", nargs="*")
    p_asr.add_argument("--model", default="small.en")
    p_probe = sub.add_parser("probe", help="inspect the final video")
    p_probe.add_argument("video", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    work = Path(os.environ.get("VIDEO_WORK", HERE / "work"))
    if args.command == "sheets":
        sheets(args.scenes, args.quality, args.every, work)
    elif args.command == "asr":
        asr(args.keys, args.model, work)
    else:
        probe(args.video)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
