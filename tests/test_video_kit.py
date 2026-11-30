"""Tests for the video kit's logic that runs without Manim or the voice model."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import narration
import qa
import render
from render import Job

KIT = Path(__file__).resolve().parents[1] / "skills" / "explain-codebase" / "assets" / "video-kit"


def test_plan_renders_longest_first() -> None:
    durations = {
        "o1": {"dur": 2.0},
        "o2": {"dur": 7.0},
        "s1": {"dur": 11.0},
        "s2": {"dur": 12.0},
        "s3": {"dur": 3.0},
    }
    jobs = render.plan([], durations)
    assert [j.scene for j in jobs] == ["S01_Sync", "S00_Open"]
    assert jobs[0] == Job("S01_Sync", "scenes.py", 26.0)


def test_plan_rejects_unknown_scenes() -> None:
    with pytest.raises(SystemExit, match="unknown scenes: S99"):
        render.plan(["S99"], {})


@pytest.mark.parametrize(
    ("script", "heard", "score", "diffs"),
    [
        ("Pit now, or stay out?", "pit now or stay out", 1.0, []),
        ("Fast A P I serves it", "fast API serves it", 0.6, ["a p i → api"]),
    ],
)
def test_similarity(script: str, heard: str, score: float, diffs: list[str]) -> None:
    got_score, got_diffs = qa.similarity(script, heard)
    assert got_score == pytest.approx(score, abs=0.01)
    assert got_diffs == diffs


def test_starter_narration_is_consistent() -> None:
    scenes = {scene for scene, _file, _title in narration.CHAPTERS}
    assert scenes == set(narration.SCENES)
    keys = [key for segments in narration.SCENES.values() for key, _text in segments]
    assert len(keys) == len(set(keys)), "segment keys must be unique across the video"
    rows, layers = narration.SPINE["rows"], narration.SPINE["layers"]
    assert isinstance(rows, list)
    assert isinstance(layers, dict)
    assert all(0 <= a <= b < len(rows) for a, b in layers.values())


def test_every_chapter_scene_is_defined_in_its_file() -> None:
    for scene, file, _title in narration.CHAPTERS:
        tree = ast.parse((KIT / file).read_text(encoding="utf-8"))
        assert scene in {node.name for node in tree.body if isinstance(node, ast.ClassDef)}


def test_every_said_key_exists_in_the_narration() -> None:
    keys = {key for segments in narration.SCENES.values() for key, _text in segments}
    tree = ast.parse((KIT / "scenes.py").read_text(encoding="utf-8"))
    said = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", None) == "say"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    assert said == keys
