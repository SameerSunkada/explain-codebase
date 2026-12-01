"""The video's script and settings: the one file every other script reads.

This starter is a complete, tiny video about how this kit keeps pictures in sync with the
voice. Render it once to check the setup works, then replace everything below with the real
explanation (one scene per section of DETAILED_EXPLANATION.md).

Writing rules (details in the skill's references/video.md):
* Write for the ear: short sentences, plain words, "you", one idea per sentence.
* Each sentence is one visual beat; scenes call ``self.at(i)`` to act on sentence i.
* End a sentence with "~" for an extra beat of silence (never spoken or shown).
* Put respellings for the voice in SPOKEN, and phonemes for stubborn names in LEXICON.
"""

TITLE = "Video kit, explained"
# The repository the video quotes code from, relative to this folder (or absolute).
REPO = "."
# An English Kokoro voice: af_heart, af_bella, af_nicole (American female), am_michael,
# am_fenrir, am_puck (American male), bf_emma, bf_isabella (British female), bm_george,
# bm_lewis (British male), and others.
VOICE = "af_heart"
SPEED = 0.86  # about 155 words a minute: an unhurried teaching pace

# (scene class, file, chapter title), in the order they play. One scene per chapter.
CHAPTERS = [
    ("S00_Open", "scenes.py", "Cold open: one question"),
    ("S01_Sync", "scenes.py", "1 · The voice sets the clock"),
]

# The spine: the one function to remember, condensed, shown by NScene.where(layer) with that
# layer highlighted ("you are here"). Layers are 0-based, inclusive row ranges.
SPINE = {
    "path": "the pipeline  ·  how this video is made",
    "language": "pipeline.py",
    "rows": [
        "def make_video():",
        "    script = write_narration()        # narration.py",
        "    voice = synthesize(script)        # tts.py",
        "    scenes = animate(voice.timings)   # scenes.py",
        "    clips = render(scenes)            # render.py",
        "    return build(clips)               # build.py",
    ],
    "layers": {"script": (1, 1), "voice": (2, 2), "scenes": (3, 3), "build": (4, 5)},
}

# scene -> [(segment key, text)]. Keys are unique across the whole video.
SCENES = {
    "S00_Open": [
        ("o1", "How does an animation know when to move?~"),
        (
            "o2",
            "In this video, every picture is timed by the narration itself. "
            "Let me show you the trick, in under two minutes.",
        ),
    ],
    "S01_Sync": [
        (
            "s1",
            "Start with the pipeline. First, the narration is written. "
            "Then a voice reads it, one sentence at a time. "
            "And only then are the scenes drawn, around the voice.",
        ),
        (
            "s2",
            "Here is the method that does it. Say plays one segment of the narration. "
            "It remembers when that segment started. "
            "And when the block of animation ends, it waits for the voice to finish.",
        ),
        ("s3", "So the voice sets the clock, and the pictures follow it.~"),
    ],
}

# Respellings for the voice only; subtitles keep the written form. Whole words, longest first.
SPOKEN = [("TTS", "T T S")]
# Phonemes (Kokoro/misaki IPA) for names the voice still gets wrong, e.g. {"Dijkstra": "dˈaɪkstɹə"}.
LEXICON: dict[str, str] = {}
