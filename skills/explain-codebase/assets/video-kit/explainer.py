"""Theme, drawing helpers, code panels and the narrated-scene base class.

Scene files start with ``from explainer import *`` and subclass ``NScene``. Everything a scene
needs (Manim, the palette, ``T``/``C`` text helpers, ``CodePanel``, ``src``) comes from here.

Paths:
* narration audio and timings live in ``VIDEO_WORK`` (default: ``work/`` beside this file);
* quoted code comes from ``narration.REPO`` (a path relative to this folder, or absolute).

Manim's API is dynamic, so this module is excluded from strict type checking; the pure logic
it relies on lives in ``speech.py``.
"""

from __future__ import annotations

import json
import os
import platform
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from manim import *
from pygments import lex
from pygments.lexers import TextLexer, get_lexer_for_filename
from pygments.token import Token
from pygments.util import ClassNotFound

import narration as N

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("VIDEO_WORK", HERE / "work"))
AUDIO = WORK / "audio"
TIMING = WORK / "timing"
REPO = (HERE / getattr(N, "REPO", ".")).resolve()
GAP = 0.7  # breath between narration segments, in seconds

# ── palette (3Blue1Brown-flavoured; colour means the same thing all video long) ─────────────
BG = "#0f1116"
INK = "#ECECEC"
DIM = "#8A8F98"
FAINT = "#3A3F48"
BLUE = "#58C4DD"
TEAL = "#5CD0B3"
GREEN = "#83C167"
YELLOW = "#F4D345"
GOLD = "#E8B04B"
ORANGE = "#FF8C42"
RED = "#FC6255"
PINK = "#E07A9F"
PURPLE = "#A78BDA"
PANEL = "#16191f"
ACCENTS = [BLUE, ORANGE, YELLOW, GREEN, PURPLE, TEAL, GOLD, PINK, RED]

# ── fonts: installed by default on each OS; override with VIDEO_SERIF / VIDEO_MONO / VIDEO_SYMBOL
_FONTS = {
    "Windows": ("Palatino Linotype", "Consolas", "Segoe UI Symbol"),
    "Darwin": ("Palatino", "Menlo", "Apple Symbols"),
}
_DEFAULT_FONTS = ("DejaVu Serif", "DejaVu Sans Mono", "DejaVu Sans")
_serif, _mono, _symbol = _FONTS.get(platform.system(), _DEFAULT_FONTS)
SERIF = os.environ.get("VIDEO_SERIF", _serif)
MONO = os.environ.get("VIDEO_MONO", _mono)
SYM_FONT = os.environ.get("VIDEO_SYMBOL", _symbol)
# Glyphs many serif fonts lack; they are drawn with the symbol font instead of as empty boxes.
SPECIAL = "→⇒✓✗←↑↓↔≥≤×"


@cache
def meta() -> dict:
    """Per-segment durations and sentence timings written by ``tts.py``."""
    path = AUDIO / "durations.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: run `python tts.py` before rendering")
    return json.loads(path.read_text(encoding="utf-8"))


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def T(text, size=34, color=INK, font=None, **kw):
    """Text in the house serif; glyphs the serif lacks fall back to the symbol font."""
    font = font or SERIF
    if any(ch in text for ch in SPECIAL):
        markup = _escape(text)
        for ch in SPECIAL:
            markup = markup.replace(ch, f'<span font_family="{SYM_FONT}">{ch}</span>')
        return MarkupText(markup, font=font, font_size=size, color=color, **kw)
    return Text(text, font=font, font_size=size, color=color, **kw)


def C(text, size=26, color=INK, **kw):
    """Monospaced text, for identifiers and short code."""
    return Text(text, font=MONO, font_size=size, color=color, **kw)


def box(width, height, color=BLUE, fill=0.12, radius=0.14, stroke=2.5):
    return RoundedRectangle(
        width=width,
        height=height,
        corner_radius=radius,
        stroke_color=color,
        stroke_width=stroke,
        fill_color=color,
        fill_opacity=fill,
    )


def labeled_box(label, width, height, color=BLUE, size=28, font=None, sub=None, sub_size=20):
    """A rounded box with a label (and optional sub-label), shrunk to fit."""
    b = box(width, height, color)
    title = T(label, size, INK, font=font)
    g = (
        VGroup(title, T(sub, sub_size, color, font=font)).arrange(DOWN, buff=0.12)
        if sub
        else VGroup(title)
    )
    if g.width > width - 0.3:
        g.scale_to_fit_width(width - 0.3)
    if g.height > height - 0.12:
        g.scale_to_fit_height(height - 0.12)
    return VGroup(b, g.move_to(b))


def arrow(a, b, color=DIM, buff=0.12, sw=3, tip=0.18):
    return Arrow(
        a,
        b,
        buff=buff,
        color=color,
        stroke_width=sw,
        max_tip_length_to_length_ratio=0.25,
        tip_length=tip,
    )


def illustrative(mobject, size=18):
    """A small 'illustrative' tag under made-up data, so nobody mistakes it for a measurement."""
    return T("illustrative", size, DIM).next_to(mobject, DOWN, buff=0.12)


def fit(mobject, width=12.6, height=6.6):
    """Shrink a mobject (never enlarge it) so it fits inside the frame's safe area."""
    if mobject.width > width:
        mobject.scale_to_fit_width(width)
    if mobject.height > height:
        mobject.scale_to_fit_height(height)
    return mobject


def chapter_card(number, title, color=BLUE, kicker=None):
    ttl = T(title, 56)
    if ttl.width > 12.4:
        ttl.scale_to_fit_width(12.4)
    g = VGroup(
        T(f"{number:02d}", 30, color, font=MONO),
        ttl,
        Line(LEFT * 3.2, RIGHT * 3.2, color=color, stroke_width=3),
    )
    if kicker:
        g.add(T(kicker, 28, DIM))
    return g.arrange(DOWN, buff=0.3)


def question_card(text, color=YELLOW, width=11.5):
    """The question a section answers, asked the way a newcomer would ask it."""
    q = T(text, 40, INK)
    if q.width > width - 0.8:
        q.scale_to_fit_width(width - 0.8)
    tag = T("THE QUESTION", 20, color, font=MONO)
    frame = RoundedRectangle(
        width=max(q.width + 1.0, 6),
        height=q.height + 1.2,
        corner_radius=0.18,
        stroke_color=color,
        stroke_width=2.5,
        fill_color=color,
        fill_opacity=0.06,
    )
    q.move_to(frame).shift(DOWN * 0.12)
    tag.next_to(frame.get_top(), DOWN, buff=0.16)
    return VGroup(frame, tag, q)


def takeaway(text, color=GOLD, width=12.0):
    """A one-sentence summary card for the end of a section."""
    t = T(text, 32, INK)
    if t.width > width - 0.8:
        t.scale_to_fit_width(width - 0.8)
    tag = T("IN ONE SENTENCE", 18, color, font=MONO)
    frame = RoundedRectangle(
        width=t.width + 0.9,
        height=t.height + 1.0,
        corner_radius=0.16,
        stroke_color=color,
        stroke_width=2,
        fill_color=PANEL,
        fill_opacity=1,
    )
    t.move_to(frame).shift(DOWN * 0.12)
    tag.next_to(frame.get_top(), DOWN, buff=0.12)
    return VGroup(frame, tag, t)


def window(width, height, title="", color=DIM, title_size=18):
    """A desktop or terminal window: frame, title bar, three dots."""
    frame = RoundedRectangle(
        width=width,
        height=height,
        corner_radius=0.12,
        stroke_color=color,
        stroke_width=2,
        fill_color=PANEL,
        fill_opacity=1,
    )
    bar = Rectangle(width=width, height=0.38, stroke_width=0, fill_color="#22262e", fill_opacity=1)
    bar.align_to(frame, UP)
    dots = VGroup(*[Dot(radius=0.06, color=c) for c in (RED, YELLOW, GREEN)]).arrange(
        RIGHT, buff=0.1
    )
    dots.move_to(bar.get_left() + RIGHT * 0.35)
    g = VGroup(frame, bar, dots)
    if title:
        t = T(title, title_size, DIM, font=MONO)
        if t.width > width - 1.4:
            t.scale_to_fit_width(width - 1.4)
        g.add(t.move_to(bar))
    return g


def histogram(values, axes, bins, color=BLUE, max_height=2.0, opacity=0.75):
    """Bars standing on an existing ``Axes``."""
    import numpy as np

    counts, edges = np.histogram(values, bins=bins)
    peak = max(counts.max(), 1)
    bars = VGroup()
    for count, lo, hi in zip(counts, edges[:-1], edges[1:], strict=True):
        if count == 0:
            continue
        p0, p1 = axes.c2p(lo, 0), axes.c2p(hi, 0)
        h = max_height * count / peak
        bar = Rectangle(
            width=(p1[0] - p0[0]) * 0.92,
            height=h,
            stroke_width=0,
            fill_color=color,
            fill_opacity=opacity,
        )
        bars.add(bar.move_to([(p0[0] + p1[0]) / 2, p0[1] + h / 2, 0]))
    return bars


# ── code from the repository ─────────────────────────────────────────────────────────────────
CODE_COLORS = [
    (Token.Comment, "#6A737D"),
    (Token.Literal.String, "#A8D8A0"),
    (Token.Literal.Number, "#F5A962"),
    (Token.Keyword.Constant, "#F5A962"),
    (Token.Keyword, "#C792EA"),
    (Token.Operator.Word, "#C792EA"),
    (Token.Name.Builtin, "#82AAFF"),
    (Token.Name.Function, "#82AAFF"),
    (Token.Name.Class, "#FFCB6B"),
    (Token.Name.Decorator, "#FFCB6B"),
    (Token.Name.Tag, "#F07178"),
    (Token.Name.Attribute, "#FFCB6B"),
    (Token.Operator, "#89DDFF"),
]
COMMENT_PREFIXES = {
    ".py": ("#",),
    ".rb": ("#",),
    ".sh": ("#",),
    ".yml": ("#",),
    ".yaml": ("#",),
    ".toml": ("#",),
    ".r": ("#",),
    ".pl": ("#",),
    ".ex": ("#",),
    ".exs": ("#",),
    ".sql": ("--",),
    ".lua": ("--",),
    ".hs": ("--",),
    ".js": ("//",),
    ".jsx": ("//",),
    ".ts": ("//",),
    ".tsx": ("//",),
    ".go": ("//",),
    ".rs": ("//",),
    ".java": ("//",),
    ".kt": ("//",),
    ".c": ("//",),
    ".h": ("//",),
    ".cpp": ("//",),
    ".cc": ("//",),
    ".cs": ("//",),
    ".swift": ("//",),
    ".scala": ("//",),
    ".dart": ("//",),
    ".php": ("//", "#"),
}


def _token_color(token_type):
    for token, color in CODE_COLORS:
        if token_type in token:
            return color
    return INK


def _lexer_for(path):
    try:
        return get_lexer_for_filename(Path(path).name)
    except ClassNotFound:
        return TextLexer()


def find_line(path, needle, start=1):
    """1-based number of the first line at or after ``start`` in a repository file containing
    ``needle``. Use it to place an excerpt without hard-coding line numbers that may drift."""
    lines = (REPO / path).read_text(encoding="utf-8").splitlines()
    for number in range(start, len(lines) + 1):
        if needle in lines[number - 1]:
            return number
    raise ValueError(f"{needle!r} not found in {path}")


def src(path, *ranges, keep_comments=False):
    """Real lines from the repository, as ``[(line_number, text), ...]``.

    ``ranges`` are inclusive ``(first, last)`` line numbers; a ``(None, "...")`` row marks each
    elision between ranges. Blank lines and (unless ``keep_comments``) whole-line comments are
    dropped, so the panel shows the code the narration talks about.
    """
    lines = (REPO / path).read_text(encoding="utf-8").splitlines()
    prefixes = COMMENT_PREFIXES.get(Path(path).suffix.lower(), ("#", "//"))
    rows = []
    for k, (first, last) in enumerate(ranges):
        if k:
            rows.append((None, "..."))
        for number in range(first, last + 1):
            text = lines[number - 1]
            stripped = text.strip()
            if not stripped or (not keep_comments and stripped.startswith(prefixes)):
                continue
            rows.append((number, text.rstrip()))
    body = [t for n, t in rows if n is not None]
    indent = min(len(t) - len(t.lstrip()) for t in body) if body else 0
    return [(n, t[indent:] if n is not None else t) for n, t in rows]


class CodePanel(VGroup):
    """Syntax-highlighted code in a window, one mobject per line, with a movable highlight.

    ``rows`` is ``[(line_number | None | "", text)]`` (from ``src``). ``None`` draws an
    elision row; ``""`` draws a line without a number. The language is taken from ``path``
    (the part before any "  ·  " caption) unless ``language_path`` is given.
    """

    def __init__(
        self,
        rows,
        path="",
        size=19,
        max_width=12.6,
        line_gap=0.34,
        min_width=0,
        number_color="#4B515C",
        language_path=None,
        **kw,
    ):
        super().__init__(**kw)
        self.rows = rows
        self.code = VGroup()
        self.nums = VGroup()
        self.marks = VGroup()
        lexer = _lexer_for(language_path or path.split("  ·")[0].strip() or "x.txt")
        for i, (number, text) in enumerate(rows):
            y = -i * line_gap
            if number is None:
                line = Text("...", font=MONO, font_size=size, color="#6A737D")
                line.move_to([0, y, 0], aligned_edge=LEFT)
            elif text.strip():
                markup = "".join(
                    f'<span foreground="{_token_color(tt)}">{_escape(v)}</span>'
                    for tt, v in lex(text, lexer)
                    if v != "\n"
                )
                # A background-coloured first glyph pins the baseline, so lines that start with
                # spaces or punctuation still align; it is removed after positioning.
                line = MarkupText(
                    f'<span foreground="{BG}">x</span>' + markup, font=MONO, font_size=size
                )
                pin = line[0]
                line.shift([-pin.get_left()[0], y - pin.get_center()[1] - 0.02, 0])
                line.remove(pin)
            else:
                line = VectorizedPoint([0, y, 0])
            self.code.add(line)
            self.marks.add(VectorizedPoint([0, y, 0]))
            if number in (None, ""):
                num = VectorizedPoint([-0.25, y, 0])
            else:
                num = T(str(number), size * 0.85, number_color, font=MONO)
                num.move_to([-0.25, y, 0], aligned_edge=RIGHT)
            self.nums.add(num)
        self.line_gap = line_gap
        body = VGroup(self.nums, self.code, self.marks)
        width = max(body.width + 0.8, min_width)
        height = len(rows) * line_gap + 0.55
        self.frame = window(width, height + 0.38, path)
        body.move_to(self.frame.get_center() + DOWN * 0.19)
        body.align_to(self.frame, LEFT).shift(RIGHT * 0.35)
        self.hl = Rectangle(
            width=width - 0.2, height=line_gap, stroke_width=0, fill_color=YELLOW, fill_opacity=0.0
        )
        self.hl.move_to(self.marks[0]).set_x(self.frame.get_center()[0])
        self.add(self.frame, self.hl, self.nums, self.code, self.marks)
        if self.width > max_width:
            self.scale_to_fit_width(max_width)

    def span(self, i, j=None):
        """Top and bottom y of rows i..j at the panel's current scale."""
        j = i if j is None else j
        gap = self.frame[1].height / 0.38 * self.line_gap
        return self.marks[i].get_center()[1] + gap / 2, self.marks[j].get_center()[1] - gap / 2

    def focus(self, i, j=None, color=YELLOW, dim=0.32):
        """Animation: move the highlight onto rows i..j and dim the others."""
        j = i if j is None else j
        top, bottom = self.span(i, j)
        target = Rectangle(
            width=self.hl.width,
            height=top - bottom,
            stroke_width=0,
            fill_color=color,
            fill_opacity=0.13,
        )
        target.move_to([self.hl.get_center()[0], (top + bottom) / 2, 0])
        anims = [Transform(self.hl, target)]
        for group in (self.code, self.nums):
            anims += [
                m.animate.set_opacity(1.0 if i <= k <= j else dim) for k, m in enumerate(group)
            ]
        return AnimationGroup(*anims)

    def unfocus(self):
        target = self.hl.copy().set_fill(opacity=0)
        return AnimationGroup(
            Transform(self.hl, target),
            *[m.animate.set_opacity(1) for m in [*self.code, *self.nums]],
        )

    def find(self, needle, start=0):
        """Index of the first row at or after ``start`` whose text contains ``needle``."""
        for k in range(start, len(self.rows)):
            if needle in self.rows[k][1]:
                return k
        raise KeyError(needle)


def spine_panel(size=19, max_width=12.6):
    """The spine (narration.SPINE) as a code panel: the whole system on one screen."""
    spine = N.SPINE
    return CodePanel(
        [("", row) for row in spine["rows"]],
        spine["path"],
        size=size,
        max_width=max_width,
        language_path=spine.get("language", spine["path"]),
    )


# ── the narrated scene ───────────────────────────────────────────────────────────────────────
class NScene(Scene):
    """A scene whose timing is driven by narration.

    ``with self.say(key):`` plays one narration segment and waits for it to finish;
    ``self.at(i)`` waits until sentence i of that segment starts, so visuals land on the words.
    """

    def setup(self):
        self.camera.background_color = BG
        self.d = 1.0
        self._marks = []
        self._t0 = 0.0
        self._starts = [0.0]

    @contextmanager
    def say(self, key):
        segment = meta()[key]
        self.d = segment["dur"]
        self._t0 = self.renderer.time
        self._starts = segment["starts"]
        self._marks.append((key, self._t0, self.d))
        self.add_sound(str(AUDIO / f"{key}.wav"))
        yield self.d
        remaining = self.d + GAP - (self.renderer.time - self._t0)
        if remaining > 0.04:
            self.wait(remaining)

    def at(self, i, lead=0.15):
        """Wait until sentence i of the current segment starts (minus a small lead)."""
        target = self._t0 + self._starts[min(i, len(self._starts) - 1)] - lead
        remaining = target - self.renderer.time
        if remaining > 0.04:
            self.wait(remaining)

    def left(self, i=None):
        """Seconds until sentence i starts (or the segment ends). Use as an animation's run_time."""
        end = self._t0 + (self._starts[i] if i is not None else self.d)
        return max(end - self.renderer.time, 0.3)

    def tear_down(self):
        TIMING.mkdir(parents=True, exist_ok=True)
        (TIMING / f"{type(self).__name__}.json").write_text(
            json.dumps({"marks": self._marks, "total": self.renderer.time}), encoding="utf-8"
        )

    def clear_all(self, run_time=0.8):
        if self.mobjects:
            self.play(*[FadeOut(m) for m in self.mobjects], run_time=run_time)

    def chapter(self, number, title, color=BLUE, hold=1.4, kicker=None):
        """A chapter title card: number, title, rule and optional kicker line."""
        card = chapter_card(number, title, color, kicker)
        anims = [FadeIn(card[0], shift=UP * 0.2), Write(card[1]), GrowFromCenter(card[2])]
        if kicker:
            anims.append(FadeIn(card[3], shift=UP * 0.1))
        self.play(*anims, run_time=1.3)
        self.wait(hold)
        self.play(FadeOut(card, shift=UP * 0.3), run_time=0.7)

    def where(self, layer, color=GOLD):
        """Show the spine with one layer highlighted and a 'you are here' tag. Returns the group,
        which the caller fades out when it moves on."""
        panel = spine_panel(size=18, max_width=10.2).to_edge(LEFT, buff=0.35)
        first, last = N.SPINE["layers"][layer]
        self.play(FadeIn(panel, shift=UP * 0.2), run_time=0.8)
        self.play(panel.focus(first, last, color=color), run_time=0.9)
        top, bottom = panel.span(first, last)
        tag = VGroup(T("← you are", 26, color), T("here", 26, color)).arrange(
            DOWN, buff=0.08, aligned_edge=RIGHT
        )
        tag.next_to(panel, RIGHT, buff=0.2).set_y((top + bottom) / 2)
        self.play(Write(tag), run_time=0.6)
        return VGroup(panel, tag)

    def move_here(self, here, layer, color=GOLD, run_time=0.6):
        """Move a 'you are here' view returned by where() to another layer of the spine."""
        panel, tag = here
        first, last = N.SPINE["layers"][layer]
        top, bottom = panel.span(first, last)
        self.play(
            panel.focus(first, last, color=color),
            tag.animate.set_y((top + bottom) / 2).set_color(color),
            run_time=run_time,
        )
