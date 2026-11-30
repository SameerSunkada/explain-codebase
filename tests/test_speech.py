from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from speech import (
    Caption,
    caption_cards,
    captions_for_segment,
    estimate_minutes,
    ffmetadata,
    mmss,
    normalized_words,
    pause_after,
    sentences,
    shown,
    spoken,
    srt,
    srt_timestamp,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("One. Two? Three!", ["One.", "Two?", "Three!"]),
        ("Pit or stay out?~ Now the trick.", ["Pit or stay out?~", "Now the trick."]),
        ("It costs 3.58 seconds. Lap 7 matters.", ["It costs 3.58 seconds.", "Lap 7 matters."]),
        ("e.g. this stays together.", ["e.g. this stays together."]),
        ("   ", []),
    ],
)
def test_sentences(text: str, expected: list[str]) -> None:
    assert sentences(text) == expected


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [("Stay out.~", "Stay out."), ("Why? ~", "Why?"), ("Plain.", "Plain.")],
)
def test_shown_drops_the_beat_marker(sentence: str, expected: str) -> None:
    assert shown(sentence) == expected


@pytest.mark.parametrize(
    ("sentence", "seconds"),
    [("A.", 0.42), ("A?", 0.62), ("A!", 0.45), ("A.~", 1.05), ("A:", 0.35), ("A", 0.3), ("", 0.3)],
)
def test_pause_after(sentence: str, seconds: float) -> None:
    assert pause_after(sentence) == seconds


@pytest.mark.parametrize(
    ("sentence", "rewrites", "expected"),
    [
        ("FastAPI serves it.", [("FastAPI", "Fast A P I")], "Fast A P I serves it."),
        ("A RAG fragment.", [("RAG", "rag")], "A rag fragment."),
        (
            "F1 StratLab and F1.",
            [("F1", "F one"), ("F1 StratLab", "F one Strat Lab")],
            "F one Strat Lab and F one.",
        ),
        ("Off by 0.4 seconds.", [], "Off by point four seconds."),
        ("Gap of 3.58 s.~", [], "Gap of 3 point five eight s."),
        ("Version 2.0.1 at 127.0.0.1.", [], "Version 2.0.1 at 127.0.0.1."),
    ],
)
def test_spoken(sentence: str, rewrites: list[tuple[str, str]], expected: str) -> None:
    assert spoken(sentence, rewrites) == expected


def test_spoken_can_keep_decimals() -> None:
    assert spoken("0.5 s", read_decimals=False) == "0.5 s"


def test_estimate_minutes() -> None:
    assert estimate_minutes(["word " * 155, "two words"]) == pytest.approx(157 / 155)


def _ink(text: str) -> str:
    return "".join(ch for ch in text if not ch.isspace())


@given(st.text(alphabet=st.characters(categories=("L", "Zs", "P")), max_size=300))
def test_caption_cards_keep_every_character_and_respect_width(text: str) -> None:
    cards = caption_cards(text, width=20, lines=2)
    assert _ink("".join(cards)) == _ink(shown(text))
    assert all(len(line) <= 20 for c in cards for line in c.split("\n"))
    assert all(len(c.split("\n")) <= 2 for c in cards)


def test_captions_for_segment_split_time_by_length() -> None:
    long = (
        "This sentence is long enough that it really has to be split across "
        "two separate caption cards on the screen."
    )
    caps = captions_for_segment(["Short one.", long], [0.1, 2.0], [1.0, 8.0], offset=10.0)
    assert caps[0] == Caption(10.1, 11.25, "Short one.")
    assert caps[1].start == 12.0
    assert caps[-1].end == pytest.approx(18.25)
    assert len(caps) == 3


def test_captions_require_matching_lengths() -> None:
    with pytest.raises(ValueError, match="zip"):
        captions_for_segment(["a."], [0.0, 1.0], [1.0], offset=0.0)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "00:00:00,000"), (61.5, "00:01:01,500"), (3725.0004, "01:02:05,000")],
)
def test_srt_timestamp(seconds: float, expected: str) -> None:
    assert srt_timestamp(seconds) == expected


def test_srt_numbers_cards_from_one() -> None:
    text = srt([Caption(0.0, 1.0, "A"), Caption(1.0, 2.5, "B")])
    assert text.startswith("1\n00:00:00,000 --> 00:00:01,000\nA\n")
    assert "\n2\n00:00:01,000 --> 00:00:02,500\nB\n" in text


def test_ffmetadata_chapters_and_escaping() -> None:
    meta = ffmetadata("A=B; demo", [(0.0, "Intro"), (12.5, "1 · Next")], total=30.0)
    assert meta.splitlines()[:2] == [";FFMETADATA1", "title=A\\=B\\; demo"]
    assert "START=0\nEND=12500\ntitle=Intro" in meta
    assert "START=12500\nEND=30000\ntitle=1 · Next" in meta


@pytest.mark.parametrize(("seconds", "expected"), [(0, "0:00"), (75.9, "1:15"), (3725, "1:02:05")])
def test_mmss(seconds: float, expected: str) -> None:
    assert mmss(seconds) == expected


def test_normalized_words() -> None:
    assert normalized_words("It's 3.5 — fast, OK?") == ["it's", "3", "5", "fast", "ok"]
