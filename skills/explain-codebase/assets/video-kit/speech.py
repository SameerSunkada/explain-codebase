"""Pure text and timing helpers for the video kit: no third-party imports.

Narration is written once and used three ways: spoken by the voice, shown as subtitles,
and used to time animations. These helpers keep the three consistent.

Conventions in narration text:

* A sentence ending in ``~`` gets an extra beat of silence after it. The ``~`` is never
  spoken or shown.
* ``spoken()`` rewrites names, acronyms and numbers for the voice only; subtitles keep the
  written form.
"""

from __future__ import annotations

import re
import textwrap
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

BEAT = "~"
# Silence after a sentence, by its last character. The values were tuned by ear for a
# teaching pace (~155 words a minute at Kokoro speed 0.86): long enough to let an idea
# land, short enough not to drag.
PAUSE_AFTER: Mapping[str, float] = {".": 0.42, "?": 0.62, "!": 0.45, BEAT: 1.05, ":": 0.35}
DEFAULT_PAUSE_S = 0.3
TEACHING_WPM = 155

SENTENCE_BREAK = re.compile(r"(?<=[.?!~])\s+(?=[A-Z0-9\"'])")
# A decimal like 0.771 or 3.58, but not part of a version (2.0.1) or an address (127.0.0.1).
DECIMAL = re.compile(r"(?<![\d.])(\d*)\.(\d+)(?!\.\d)")
DIGIT_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
WORD = re.compile(r"[\w']+")


@dataclass(frozen=True, slots=True)
class Caption:
    """One subtitle card."""

    start: float
    end: float
    text: str


def sentences(text: str) -> list[str]:
    """Split a narration segment into sentences, keeping any trailing beat marker."""
    stripped = text.strip()
    return SENTENCE_BREAK.split(stripped) if stripped else []


def shown(sentence: str) -> str:
    """A sentence as subtitles show it: without the beat marker."""
    return sentence.strip().removesuffix(BEAT).rstrip()


def pause_after(sentence: str) -> float:
    """Seconds of silence after a sentence, from how it ends."""
    stripped = sentence.strip()
    return PAUSE_AFTER.get(stripped[-1:], DEFAULT_PAUSE_S) if stripped else DEFAULT_PAUSE_S


def _read_decimal(match: re.Match[str]) -> str:
    whole, fraction = match.group(1), match.group(2)
    digits = " ".join(DIGIT_WORDS[int(d)] for d in fraction)
    return f"point {digits}" if whole in {"", "0"} else f"{whole} point {digits}"


def spoken(
    sentence: str, rewrites: Sequence[tuple[str, str]] = (), *, read_decimals: bool = True
) -> str:
    """A sentence as the voice should say it.

    Each rewrite replaces whole tokens only (so ``RAG`` never touches ``fragment``), longest
    first (so ``F1 StratLab`` wins over ``F1``). Decimals are read digit by digit after the
    point, which text-to-speech engines otherwise often read as a whole number.
    """
    text = shown(sentence)
    for written, said in sorted(rewrites, key=lambda pair: len(pair[0]), reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(written)}(?!\w)", said, text)
    return DECIMAL.sub(_read_decimal, text) if read_decimals else text


def word_count(text: str) -> int:
    """Words in a piece of narration, ignoring punctuation."""
    return len(WORD.findall(text))


def estimate_minutes(segments: Iterable[str], wpm: int = TEACHING_WPM) -> float:
    """Rough spoken length of some narration, before any audio exists."""
    return sum(word_count(s) for s in segments) / wpm


def caption_cards(sentence: str, width: int = 46, lines: int = 2) -> list[str]:
    """Split one sentence into subtitle cards of at most ``lines`` lines of ``width`` chars."""
    wrapped = textwrap.wrap(shown(sentence), width)
    return ["\n".join(wrapped[i : i + lines]) for i in range(0, len(wrapped), lines)]


def captions_for_segment(
    texts: Sequence[str], starts: Sequence[float], ends: Sequence[float], offset: float
) -> list[Caption]:
    """Subtitle cards for one narration segment.

    ``texts``, ``starts`` and ``ends`` describe its sentences (times relative to the segment);
    ``offset`` is when the segment starts in the final video. A long sentence is split into
    several cards whose durations are proportional to their length. The last card of each
    sentence lingers a quarter second so it can be read to the end.
    """
    out: list[Caption] = []
    for text, start, end in zip(texts, starts, ends, strict=True):
        cards = caption_cards(text)
        total = sum(len(c) for c in cards) or 1
        t = offset + start
        for k, card in enumerate(cards):
            span = (end - start) * len(card) / total
            linger = 0.25 if k == len(cards) - 1 else 0.0
            out.append(Caption(round(t, 3), round(t + span + linger, 3), card))
            t += span
    return out


def srt_timestamp(seconds: float) -> str:
    """``HH:MM:SS,mmm`` for SubRip files."""
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def srt(captions: Iterable[Caption]) -> str:
    """A SubRip subtitle file."""
    blocks = [
        f"{i}\n{srt_timestamp(c.start)} --> {srt_timestamp(c.end)}\n{c.text}\n"
        for i, c in enumerate(captions, start=1)
    ]
    return "\n".join(blocks)


def ffmetadata(title: str, chapters: Sequence[tuple[float, str]], total: float) -> str:
    """An ffmpeg metadata file with one chapter per ``(start_seconds, title)``."""
    lines = [";FFMETADATA1", f"title={_escape_meta(title)}"]
    for i, (start, name) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else total
        lines += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={round(start * 1000)}",
            f"END={round(end * 1000)}",
            f"title={_escape_meta(name)}",
        ]
    return "\n".join(lines) + "\n"


def _escape_meta(value: str) -> str:
    return re.sub(r"([=;#\\\n])", r"\\\1", value)


def mmss(seconds: float) -> str:
    """``M:SS`` (or ``H:MM:SS``) for chapter lists."""
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def normalized_words(text: str) -> list[str]:
    """Lowercase words without punctuation, for comparing a transcript with a script."""
    return [w.lower().strip("'") for w in WORD.findall(text)]
