from __future__ import annotations

from pathlib import Path

import pytest

import install
from install import BY_NAME, InstallError, personal_folders


def make_home(tmp_path: Path, *markers: str) -> Path:
    home = tmp_path / "home"
    for marker in markers:
        (home / marker).mkdir(parents=True)
    return home


@pytest.mark.parametrize(
    ("agents", "expected"),
    [
        (["claude"], [".claude/skills"]),
        (["claude", "cursor", "opencode"], [".claude/skills"]),  # both read ~/.claude/skills
        (["codex", "cursor"], [".codex/skills"]),  # Cursor reads ~/.codex/skills
        (["cursor"], [".agents/skills"]),
        (["gemini", "cursor"], [".gemini/skills", ".agents/skills"]),
        (["cursor", "gemini", "opencode"], [".agents/skills"]),  # all three read ~/.agents/skills
        (
            ["claude", "codex", "copilot", "gemini"],
            [".claude/skills", ".codex/skills", ".copilot/skills", ".gemini/skills"],
        ),
    ],
)
def test_personal_folders_cover_every_agent_without_duplicates(
    agents: list[str], expected: list[str]
) -> None:
    assert personal_folders(BY_NAME[a] for a in agents) == expected


def test_default_install_goes_to_detected_agents(tmp_path: Path) -> None:
    home = make_home(tmp_path, ".claude", ".codex", ".cursor")
    assert install.main([], home=home) == 0
    assert (home / ".claude/skills/explain-codebase/SKILL.md").is_file()
    assert (home / ".codex/skills/explain-codebase/SKILL.md").is_file()
    assert not (home / ".agents").exists()  # Cursor is already covered
    assert (home / ".claude/skills/explain-codebase/assets/video-kit/explainer.py").is_file()
    assert not list(home.rglob("__pycache__"))


def test_explicit_agents_and_project_install(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    project = tmp_path / "proj"
    assert install.main(["--project", str(project)], home=home) == 0
    assert (project / ".agents/skills/explain-codebase/SKILL.md").is_file()
    assert (project / ".claude/skills/explain-codebase/SKILL.md").is_file()
    assert install.main(["--project", str(project), "--agent", "copilot"], home=home) == 0
    assert (project / ".github/skills/explain-codebase/SKILL.md").is_file()
    assert install.main(["--agent", "gemini"], home=home) == 0
    assert (home / ".gemini/skills/explain-codebase/SKILL.md").is_file()


def test_reinstall_updates_and_uninstall_removes(tmp_path: Path) -> None:
    home = make_home(tmp_path, ".claude")
    target = home / ".claude/skills/explain-codebase"
    assert install.main([], home=home) == 0
    (target / "stale.txt").write_text("old", encoding="utf-8")
    assert install.main([], home=home) == 0
    assert not (target / "stale.txt").exists()
    assert install.main(["--uninstall"], home=home) == 0
    assert not target.exists()


def test_refuses_to_overwrite_a_different_folder(tmp_path: Path) -> None:
    home = make_home(tmp_path, ".claude")
    other = home / ".claude/skills/explain-codebase"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("---\nname: something-else\n---\n", encoding="utf-8")
    assert install.main([], home=home) == 1
    assert (other / "SKILL.md").read_text(encoding="utf-8").startswith("---\nname: something-else")
    assert install.main(["--force"], home=home) == 0
    assert install.is_this_skill(other)
    with pytest.raises(InstallError):
        (other / "SKILL.md").write_text("no front matter", encoding="utf-8")
        install.install_to(other.parent, force=False, dry_run=True)


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    home = make_home(tmp_path, ".claude")
    assert install.main(["--dry-run"], home=home) == 0
    assert not (home / ".claude/skills").exists()


def test_no_agents_found_is_reported(tmp_path: Path) -> None:
    assert install.main([], home=make_home(tmp_path)) == 1


def test_list_shows_every_agent(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    assert install.main(["--list"], home=make_home(tmp_path, ".gemini")) == 0
    text = caplog.text
    assert all(name in text for name in BY_NAME)
    assert "gemini    yes" in text
