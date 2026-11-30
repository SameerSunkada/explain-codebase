"""Example scenes. Replace them with one NScene per chapter listed in narration.CHAPTERS.

Pattern for every scene: ``with self.say(key):`` around the animation for one narration
segment, and ``self.at(i)`` before each visual beat so it lands on sentence i.
"""

from explainer import *


class S00_Open(NScene):
    def construct(self):
        with self.say("o1"):
            card = question_card("How does an animation know when to move?")
            self.play(FadeIn(card, shift=UP * 0.2), run_time=1.0)

        with self.say("o2"):
            self.play(FadeOut(card, shift=UP * 0.3), run_time=0.6)
            title = T(N.TITLE, 56)
            self.play(Write(title), run_time=1.2)
            self.at(1)
            sub = T("every picture is timed by the narration", 30, DIM).next_to(
                title, DOWN, buff=0.4
            )
            self.play(FadeIn(sub, shift=UP * 0.1), run_time=0.8)
        self.clear_all()


class S01_Sync(NScene):
    def construct(self):
        self.chapter(1, "The voice sets the clock", BLUE, kicker="narration first, pictures second")

        with self.say("s1"):
            # Shown on sentence 0, so the screen is never empty while the voice talks.
            here = self.where("script", color=BLUE)
            self.at(2)
            self.move_here(here, "voice", color=GREEN)
            self.at(3)
            self.move_here(here, "scenes", color=YELLOW)

        start = find_line("explainer.py", "def say(")
        panel = CodePanel(
            src("explainer.py", (start, start + 10)),
            "explainer.py  ·  NScene.say",
            size=19,
            max_width=11.5,
        )
        with self.say("s2"):
            self.play(FadeOut(here), FadeIn(panel, shift=UP * 0.2), run_time=0.9)
            self.at(1)
            self.play(panel.focus(panel.find("add_sound")), run_time=0.5)
            self.at(2)
            self.play(panel.focus(panel.find("self._t0 =")), run_time=0.5)
            self.at(3)
            self.play(
                panel.focus(panel.find("remaining ="), panel.find("self.wait(remaining)")),
                run_time=0.5,
            )

        with self.say("s3"):
            self.play(FadeOut(panel, shift=UP * 0.2), run_time=0.6)
            card = takeaway("The voice sets the clock; the pictures follow it.")
            self.play(FadeIn(card, shift=UP * 0.2), run_time=0.9)
        self.clear_all()
