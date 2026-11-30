"""Install the explain-codebase skill for the AI coding agents on this machine.

usage:
  python install.py                       personal install for every agent found here
  python install.py --agent codex cursor  only these agents
  python install.py --project DIR         into one project instead (shared with its team)
  python install.py --list                show agents, where they read skills, what's detected
  python install.py --uninstall           remove it again
  add --dry-run to any of these to see what would happen

The skill is a plain folder in the open Agent Skills format (SKILL.md plus files), so
"installing" is copying it where an agent looks for skills. Several agents also read other
agents' folders (Cursor and OpenCode read ~/.claude/skills, for example), so by default it is
copied to the fewest folders that cover every agent found, to avoid duplicate listings.
Re-running updates an existing install. Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

SKILL_NAME = "explain-codebase"
SOURCE = Path(__file__).resolve().parent / "skills" / SKILL_NAME
# Never copied: caches and the video kit's large, machine-specific working folders.
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "work", "kokoro", ".venv")


@dataclass(frozen=True, slots=True)
class Agent:
    """Where one agent looks for skills.

    ``home_marker`` is the folder whose presence means the agent is installed; ``personal`` is
    where it reads personal skills; ``also_reads`` lists other personal folders it reads too;
    ``project`` is its project-level folder.
    """

    name: str
    label: str
    home_marker: str
    personal: str
    project: str
    also_reads: tuple[str, ...] = ()


AGENTS: tuple[Agent, ...] = (
    Agent("claude", "Claude Code", ".claude", ".claude/skills", ".claude/skills"),
    Agent("codex", "OpenAI Codex", ".codex", ".codex/skills", ".agents/skills"),
    Agent("copilot", "GitHub Copilot", ".copilot", ".copilot/skills", ".github/skills"),
    Agent(
        "gemini", "Gemini CLI", ".gemini", ".gemini/skills", ".gemini/skills", (".agents/skills",)
    ),
    Agent(
        "opencode",
        "OpenCode",
        ".config/opencode",
        ".config/opencode/skills",
        ".opencode/skills",
        (".claude/skills", ".agents/skills"),
    ),
    Agent(
        "cursor",
        "Cursor",
        ".cursor",
        ".agents/skills",
        ".agents/skills",
        (".claude/skills", ".codex/skills"),
    ),
)
BY_NAME = {a.name: a for a in AGENTS}
# A project folder read by Codex, Cursor, OpenCode and VS Code's Copilot, plus Claude Code's.
DEFAULT_PROJECT_FOLDERS = (".agents/skills", ".claude/skills")


class InstallError(Exception):
    """An install target is occupied by something that isn't this skill."""


def detected(home: Path) -> list[Agent]:
    """Agents whose configuration folder exists in ``home``."""
    return [a for a in AGENTS if (home / a.home_marker).is_dir()]


def personal_folders(agents: Iterable[Agent]) -> list[str]:
    """The fewest personal skill folders (relative to home) that every given agent reads."""
    chosen: list[str] = []
    for agent in agents:
        if not any(folder in chosen for folder in (agent.personal, *agent.also_reads)):
            chosen.append(agent.personal)
    return chosen


def is_this_skill(folder: Path) -> bool:
    """True when ``folder`` holds a copy of this skill (so replacing it is an update)."""
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return False
    head = skill.read_text(encoding="utf-8", errors="replace").split("---", 2)
    return len(head) == 3 and any(
        line.strip() == f"name: {SKILL_NAME}" for line in head[1].splitlines()
    )


def install_to(skills_dir: Path, *, force: bool, dry_run: bool) -> str:
    """Copy the skill into ``skills_dir/<name>``; returns what was done."""
    target = skills_dir / SKILL_NAME
    if target.exists() and not is_this_skill(target) and not force:
        raise InstallError(f"{target} exists and is not this skill; use --force to replace it")
    action = "update" if target.exists() else "install"
    if not dry_run:
        if target.exists():
            shutil.rmtree(target)
        skills_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(SOURCE, target, ignore=IGNORE)
    return f"{action}: {target}"


def uninstall_from(skills_dir: Path, *, dry_run: bool) -> str | None:
    """Remove this skill from ``skills_dir`` if it is there."""
    target = skills_dir / SKILL_NAME
    if not is_this_skill(target):
        return None
    if not dry_run:
        shutil.rmtree(target)
    return f"remove: {target}"


def targets(home: Path, project: Path | None, names: Sequence[str]) -> list[Path]:
    """The skill folders to act on, from the chosen agents (or the detected ones)."""
    chosen = [BY_NAME[n] for n in names]
    if project is not None:
        folders = [a.project for a in chosen] if chosen else list(DEFAULT_PROJECT_FOLDERS)
        return [project / f for f in dict.fromkeys(folders)]
    if chosen:
        return [home / f for f in dict.fromkeys(a.personal for a in chosen)]
    return [home / f for f in personal_folders(detected(home))]


def describe(home: Path) -> str:
    """A table of agents, their folders, and whether they were found."""
    found = {a.name for a in detected(home)}
    rows = [f"{'agent':<9} {'found':<6} {'personal folder':<28} project folder"]
    rows += [
        f"{a.name:<9} {'yes' if a.name in found else 'no':<6} ~/{a.personal:<26} {a.project}"
        for a in AGENTS
    ]
    return "\n".join(rows)


def main(argv: Sequence[str] | None = None, *, home: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install the explain-codebase skill for your coding agents."
    )
    parser.add_argument(
        "--agent", nargs="+", choices=sorted(BY_NAME), default=[], help="only these agents"
    )
    parser.add_argument(
        "--project", type=Path, help="install into this project instead of your home folder"
    )
    parser.add_argument(
        "--list", action="store_true", help="show agents and where they read skills"
    )
    parser.add_argument("--uninstall", action="store_true", help="remove the skill")
    parser.add_argument(
        "--force", action="store_true", help="replace a different folder with the same name"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would happen, change nothing"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    home = home or Path.home()

    if args.list:
        logger.info("%s", describe(home))
        return 0
    folders = targets(home, args.project.resolve() if args.project else None, args.agent)
    if not folders:
        logger.info("No supported agent found in %s. Name one with --agent, or see --list.", home)
        return 1
    prefix = "(dry run) " if args.dry_run else ""
    try:
        for folder in folders:
            done = (
                uninstall_from(folder, dry_run=args.dry_run)
                if args.uninstall
                else install_to(folder, force=args.force, dry_run=args.dry_run)
            )
            if done:
                logger.info("%s%s", prefix, done)
    except InstallError as exc:
        logger.error("%s", exc)
        return 1
    if not args.uninstall and not args.dry_run:
        logger.info("Done. Restart your agent (or reload its skills) to pick it up.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
