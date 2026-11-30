from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import pytest

import repo_map
from repo_map import (
    count_newlines,
    is_skipped,
    is_test_file,
    language_of,
    makefile_targets,
    package_json_entry_points,
    pyproject_entry_points,
    strip_credentials,
)

HAS_GIT = shutil.which("git") is not None


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/app.py", "Python"),
        ("web/App.TSX", "TypeScript"),
        ("Dockerfile", "Dockerfile"),
        ("build/CMakeLists.txt", "CMake"),
        ("notes.unknownext", None),
    ],
)
def test_language_of(path: str, expected: str | None) -> None:
    assert language_of(PurePosixPath(path)) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_engine.py", True),
        ("pkg/engine_test.go", True),
        ("web/src/App.test.tsx", True),
        ("src/test/java/EngineTest.java", True),
        ("spec/models/user_spec.rb", True),
        ("tests/fixtures/data.json", False),
        ("src/engine.py", False),
        ("src/contest.py", False),
    ],
)
def test_is_test_file(path: str, expected: bool) -> None:
    assert is_test_file(PurePosixPath(path)) is expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("node_modules/x/index.js", True),
        ("app/.venv/lib/site.py", True),
        ("src/vendor/lib.go", True),
        ("src/build.py", False),
    ],
)
def test_is_skipped(path: str, expected: bool) -> None:
    assert is_skipped(PurePosixPath(path)) is expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://user:ghp_secret@github.com/o/r.git", "https://github.com/o/r.git"),
        ("https://token@gitlab.com/o/r", "https://gitlab.com/o/r"),
        ("git@github.com:o/r.git", "git@github.com:o/r.git"),
        ("https://github.com/o/r", "https://github.com/o/r"),
    ],
)
def test_strip_credentials(url: str, expected: str) -> None:
    assert strip_credentials(url) == expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [(b"", 0), (b"a\nb\n", 2), (b"a\nb", 2), (b"\x00\x01binary", None)],
)
def test_count_newlines(data: bytes, expected: int | None) -> None:
    assert count_newlines(data) == expected


def test_pyproject_entry_points() -> None:
    text = (
        '[project.scripts]\ntool = "pkg.cli:main"\n'
        '[project.gui-scripts]\ngui = "pkg.gui:run"\n'
        '[tool.poetry.scripts]\nold = "pkg.old:main"\n'
    )
    assert pyproject_entry_points(text) == {
        "tool": "pkg.cli:main",
        "gui": "pkg.gui:run",
        "old": "pkg.old:main",
    }


def test_pyproject_entry_points_tolerates_bad_toml() -> None:
    assert pyproject_entry_points("[project\nbroken") == {}


def test_package_json_entry_points() -> None:
    text = json.dumps(
        {
            "name": "web",
            "bin": {"web": "bin/web.js"},
            "main": "dist/index.js",
            "scripts": {"dev": "vite", "test": "vitest run --coverage " + "x" * 80},
        }
    )
    found = package_json_entry_points(text)
    assert found["web"] == "bin/web.js"
    assert found["main"] == "dist/index.js"
    assert found["npm run dev"] == "vite"
    assert len(found["npm run test"]) == 60
    assert found["npm run test"].endswith("…")


@pytest.mark.parametrize("text", ["not json", "[1, 2]"])
def test_package_json_entry_points_tolerates_bad_input(text: str) -> None:
    assert package_json_entry_points(text) == {}


def test_makefile_targets_skip_special_and_assignments() -> None:
    text = ".PHONY: test\nVAR := 1\nbuild:\n\tgo build\ntest: build\n\tgo test\n"
    assert makefile_targets(text) == ["build", "test"]


def write(root: Path, relative: str, text: str = "x = 1\n") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    repo = tmp_path / "sample"
    write(repo, "README.md", "# Sample\n")
    write(
        repo, "pyproject.toml", '[project]\nname = "s"\n[project.scripts]\nsample = "s.cli:main"\n'
    )
    write(repo, "src/s/cli.py", "def main():\n    return 0\n")
    write(repo, "src/s/core.py", "".join(f"v{i} = {i}\n" for i in range(50)))
    write(repo, "tests/test_core.py", "def test_x():\n    assert True\n")
    write(repo, "docs/adr/0001-use-sqlite.md", "# Use SQLite\n")
    write(repo, ".github/workflows/ci.yml", "on: push\n")
    write(repo, "node_modules/dep/index.js", "module.exports = 1\n")
    (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00binary")
    return repo


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def test_inventory_without_git(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repo_map, "run_git", lambda *_args: None)
    inventory = repo_map.build_inventory(sample)
    paths = {str(f.path) for f in inventory.files}
    assert "node_modules/dep/index.js" not in paths
    assert "src/s/core.py" in paths
    assert inventory.git is None
    assert "pyproject.toml" in inventory.manifests
    assert any("`sample` → `s.cli:main`" in e for e in inventory.entry_points)
    assert any(d.startswith("docs/ (") for d in inventory.docs)
    assert ".github/workflows/ci.yml" in inventory.docs
    text = repo_map.render(inventory)
    assert "Not a git repository" in text
    assert "| `src/s/core.py` | 50 |" in text
    assert "- 1 test files" in text
    assert "(1 skipped as binary or larger than 2 MB)" in text


@pytest.mark.skipif(not HAS_GIT, reason="git is not installed")
def test_inventory_with_git_history(sample: Path) -> None:
    git(sample, "init", "-q", "-b", "main")
    git(sample, "add", "-A")
    git(sample, "commit", "-q", "-m", "first")
    write(sample, "src/s/core.py", "v = 1\n")
    git(sample, "commit", "-q", "-am", "second: touch core")
    inventory = repo_map.build_inventory(sample, hotspots=3)
    assert inventory.git is not None
    assert inventory.git.commits == 2
    assert inventory.git.branch == "main"
    assert inventory.git.hotspots[0] == ("src/s/core.py", 2)
    # node_modules was committed, but it is still filtered out of the inventory
    assert all(not str(f.path).startswith("node_modules") for f in inventory.files)
    text = repo_map.render(inventory)
    assert "## Hotspots" in text
    assert "second: touch core" in text


def test_main_prints_markdown(sample: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert repo_map.main([str(sample), "--hotspots", "5"]) == 0
    assert capsys.readouterr().out.startswith("# Repository map: sample")


def test_main_rejects_a_file(sample: Path) -> None:
    with pytest.raises(SystemExit):
        repo_map.main([str(sample / "README.md")])
