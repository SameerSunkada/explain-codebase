"""Render the video's scenes with Manim, several at a time.

usage: python render.py [-q l|m|h] [-j JOBS] [SCENE ...]

Scenes and their files come from ``narration.CHAPTERS``; with no SCENE arguments, all of them
are rendered, longest narration first so the parallel jobs finish together. Output goes to
``<VIDEO_WORK>/media``, one log per scene to ``<VIDEO_WORK>/logs``.

Parallel renders can collide on Manim's shared text cache, so failures are retried once, one
at a time, before being reported.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import narration  # noqa: E402 - the project's narration lives beside this file

logger = logging.getLogger(__name__)

# quality flag -> (Manim's output folder name, extra flags). "h" renders 1080p at 30 fps,
# which halves render time against Manim's 60 fps default and is plenty for diagrams.
QUALITIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "l": ("480p15", ()),
    "m": ("720p30", ()),
    "h": ("1080p30", ("--frame_rate", "30")),
}
ERROR_MARKERS = ("Error", "Traceback", "Exception")


@dataclass(frozen=True, slots=True)
class Job:
    """One scene to render."""

    scene: str
    file: str
    seconds: float


def plan(names: Sequence[str], durations: dict[str, dict[str, float]]) -> list[Job]:
    """The scenes to render, longest first. Unknown names are an error."""
    chapters = {scene: file for scene, file, _title in narration.CHAPTERS}
    unknown = [n for n in names if n not in chapters]
    if unknown:
        raise SystemExit(f"unknown scenes: {', '.join(unknown)} (see narration.CHAPTERS)")
    chosen = list(names) or list(chapters)
    jobs = [
        Job(
            scene,
            chapters[scene],
            sum(durations.get(k, {}).get("dur", 0.0) for k, _ in narration.SCENES.get(scene, [])),
        )
        for scene in chosen
    ]
    return sorted(jobs, key=lambda j: j.seconds, reverse=True)


def render_one(job: Job, quality: str, work: Path) -> bool:
    """Render a scene; True when Manim reports success."""
    _folder, extra = QUALITIES[quality]
    log = work / "logs" / f"{job.scene}_{quality}.txt"
    command = [
        sys.executable,
        "-m",
        "manim",
        "render",
        f"-q{quality}",
        *extra,
        "--disable_caching",
        "--media_dir",
        str(work / "media"),
        job.file,
        job.scene,
    ]
    with log.open("w", encoding="utf-8") as handle:
        result = subprocess.run(
            command, cwd=HERE, stdout=handle, stderr=subprocess.STDOUT, check=False
        )
    return result.returncode == 0 and f"Rendered {job.scene}" in log.read_text(
        encoding="utf-8", errors="replace"
    )


def error_tail(log: Path, lines: int = 12) -> str:
    """The last error lines of a log, for the failure report."""
    text = log.read_text(encoding="utf-8", errors="replace").splitlines()
    hits = [i for i, line in enumerate(text) if any(m in line for m in ERROR_MARKERS)]
    start = hits[0] if hits else max(0, len(text) - lines)
    return "\n".join(text[start : start + lines])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render scenes with Manim in parallel.")
    parser.add_argument(
        "scenes", nargs="*", help="scene names (default: all in narration.CHAPTERS)"
    )
    parser.add_argument("-q", "--quality", choices=sorted(QUALITIES), default="l")
    parser.add_argument(
        "-j", "--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2))
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    work = Path(os.environ.get("VIDEO_WORK", HERE / "work"))
    (work / "logs").mkdir(parents=True, exist_ok=True)
    durations_path = work / "audio" / "durations.json"
    if not durations_path.exists():
        raise SystemExit(f"{durations_path} is missing: run `python tts.py` first")
    jobs = plan(args.scenes, json.loads(durations_path.read_text(encoding="utf-8")))

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        first = dict(
            zip(jobs, pool.map(lambda j: render_one(j, args.quality, work), jobs), strict=True)
        )
    results = {job: ok or render_one(job, args.quality, work) for job, ok in first.items()}

    for job, ok in results.items():
        logger.info("%s %s", "OK  " if ok else "FAIL", job.scene)
        if not ok:
            logger.info("%s", error_tail(work / "logs" / f"{job.scene}_{args.quality}.txt"))
    folder = QUALITIES[args.quality][0]
    logger.info("videos: %s", work / "media" / "videos" / "<file>" / folder)
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
