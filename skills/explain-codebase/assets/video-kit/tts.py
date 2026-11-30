"""Narration -> one WAV per segment, plus sentence timings, with the offline Kokoro voice.

usage: python tts.py [--kokoro DIR] [--voice NAME] [--speed X] [--only KEY ...]
       python tts.py --download [--kokoro DIR]     fetch the voice model (~340 MB) once

Reads ``narration.py`` beside this file (SCENES, and optionally SPOKEN, LEXICON, VOICE, SPEED)
and writes ``<VIDEO_WORK>/audio/<key>.wav`` plus ``durations.json``: each segment's length and
the start and end of every sentence, which scenes use to land visuals on the words and the
build uses for subtitles.

Each sentence is synthesised on its own and joined with a pause that depends on how it ends,
which gives the narration room to breathe. Results are cached by text, voice and speed, so
fixing one word re-voices only that segment.

The Kokoro model files (kokoro-v1.0.onnx, voices-v1.0.bin) are looked up in --kokoro, then
$KOKORO_DIR, then ./kokoro. English voices only: names starting with "a" (American) or "b"
(British), e.g. af_heart, am_michael, bf_emma, bm_george.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import narration  # noqa: E402 - the project's narration lives beside this file
from speech import pause_after, sentences, shown, spoken  # noqa: E402

logger = logging.getLogger(__name__)

SAMPLE_RATE = 24_000
LEAD_S = 0.12  # silence before the first sentence of a segment
# Silence trimming: the threshold sits just above Kokoro's noise floor; the pads keep soft
# consonants and final nasals that a tighter trim clips.
TRIM_THRESHOLD = 0.002
TRIM_PAD_START_S = 0.05
TRIM_PAD_END_S = 0.09
CACHE_VERSION = "trim-v2"  # bump to force re-synthesis after changing the trimming
DEFAULT_VOICE = "af_heart"
DEFAULT_SPEED = 0.86  # a teaching pace, about 155 words a minute
# Official kokoro-onnx release assets (Apache-2.0): ~310 MB model + ~27 MB of voices.
MODEL_URLS = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


def download_model(dest: Path) -> None:
    """Fetch the Kokoro model files into ``dest``, skipping any already there."""
    from urllib.request import urlretrieve

    dest.mkdir(parents=True, exist_ok=True)
    for name, url in MODEL_URLS.items():
        target = dest / name
        if target.is_file() and target.stat().st_size > 0:
            logger.info("already present: %s", target)
            continue
        logger.info("downloading %s ...", name)
        partial = target.with_suffix(target.suffix + ".part")
        urlretrieve(url, partial)  # fixed https URLs above, never user input
        partial.replace(target)
        logger.info("saved %s (%.0f MB)", target, target.stat().st_size / 1e6)


def trim(audio: np.ndarray[Any, np.dtype[np.float32]]) -> np.ndarray[Any, np.dtype[np.float32]]:
    """Cut leading and trailing silence, keeping a margin for soft sounds."""
    loud = np.where(np.abs(audio) > TRIM_THRESHOLD)[0]
    if len(loud) == 0:
        return audio
    start = max(0, int(loud[0]) - int(TRIM_PAD_START_S * SAMPLE_RATE))
    end = min(len(audio), int(loud[-1]) + int(TRIM_PAD_END_S * SAMPLE_RATE))
    return audio[start:end]


def find_model_dir(explicit: Path | None) -> Path:
    """Where the Kokoro model files are."""
    candidates = [
        explicit,
        Path(os.environ["KOKORO_DIR"]) if "KOKORO_DIR" in os.environ else None,
        HERE / "kokoro",
    ]
    for candidate in candidates:
        if candidate is not None and (candidate / "kokoro-v1.0.onnx").is_file():
            return candidate
    raise FileNotFoundError(
        "Kokoro model files not found. Download kokoro-v1.0.onnx and voices-v1.0.bin "
        "(see README.md) and pass --kokoro DIR or set KOKORO_DIR."
    )


def synthesize(model_dir: Path, out: Path, voice: str, speed: float, only: set[str]) -> None:
    """Voice every narration segment that changed since the last run."""
    from kokoro_onnx import Kokoro
    from misaki import en, espeak

    if voice[:1] not in {"a", "b"}:
        raise ValueError(f"voice {voice!r} is not English; use one starting with 'a' or 'b'")
    british = voice.startswith("b")
    g2p = en.G2P(trf=False, british=british, fallback=espeak.EspeakFallback(british=british))
    g2p.lexicon.golds.update(getattr(narration, "LEXICON", {}))
    tts = Kokoro(str(model_dir / "kokoro-v1.0.onnx"), str(model_dir / "voices-v1.0.bin"))
    rewrites = getattr(narration, "SPOKEN", ())

    out.mkdir(parents=True, exist_ok=True)
    meta_path = out / "durations.json"
    meta: dict[str, Any] = (
        json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    )
    phonemes: dict[str, str] = {}

    for segments in narration.SCENES.values():
        for key, text in segments:
            if only and key not in only:
                continue
            parts = sentences(text)
            said = [spoken(s, rewrites) for s in parts]
            digest = hashlib.sha1(
                json.dumps([said, voice, speed, CACHE_VERSION]).encode()
            ).hexdigest()[:12]
            if meta.get(key, {}).get("hash") == digest and (out / f"{key}.wav").exists():
                continue
            chunks = [np.zeros(int(LEAD_S * SAMPLE_RATE), np.float32)]
            starts: list[float] = []
            ends: list[float] = []
            t = LEAD_S
            for written, words in zip(parts, said, strict=True):
                ph, _ = g2p(words)
                phonemes[words] = ph
                audio, rate = tts.create(ph, voice=voice, speed=speed, is_phonemes=True)
                if rate != SAMPLE_RATE:
                    raise RuntimeError(f"unexpected sample rate {rate}")
                audio = trim(np.asarray(audio, dtype=np.float32))
                starts.append(round(t, 3))
                t += len(audio) / SAMPLE_RATE
                ends.append(round(t, 3))
                gap = pause_after(written)
                chunks += [audio, np.zeros(int(gap * SAMPLE_RATE), np.float32)]
                t += gap
            sf.write(out / f"{key}.wav", np.concatenate(chunks), SAMPLE_RATE)
            meta[key] = {
                "dur": round(ends[-1] + 0.05, 3),
                "starts": starts,
                "ends": ends,
                "text": [shown(s) for s in parts],
                "hash": digest,
            }
            logger.info("%-8s %6.2fs  %d sentences", key, meta[key]["dur"], len(parts))
            meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")

    (out / "phonemes.json").write_text(
        json.dumps(phonemes, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    total = sum(m["dur"] for m in meta.values())
    logger.info("total narration %.1f min over %d segments", total / 60, len(meta))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Voice narration.py with Kokoro.")
    parser.add_argument(
        "--kokoro", type=Path, help="folder with kokoro-v1.0.onnx and voices-v1.0.bin"
    )
    parser.add_argument("--voice", default=getattr(narration, "VOICE", DEFAULT_VOICE))
    parser.add_argument("--speed", type=float, default=getattr(narration, "SPEED", DEFAULT_SPEED))
    parser.add_argument("--only", nargs="*", default=[], help="re-voice only these segment keys")
    parser.add_argument(
        "--download",
        action="store_true",
        help="download the model files into --kokoro (default ./kokoro) and exit",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.download:
        download_model(args.kokoro or HERE / "kokoro")
        return 0
    work = Path(os.environ.get("VIDEO_WORK", HERE / "work"))
    synthesize(find_model_dir(args.kokoro), work / "audio", args.voice, args.speed, set(args.only))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
