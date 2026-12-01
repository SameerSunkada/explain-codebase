# Working on this repository

Instructions for AI coding agents (and humans) changing this repository. To *use* the skill on another codebase, read `skills/explain-codebase/SKILL.md` instead.

## What's here

- `skills/explain-codebase/` is the skill, in the open Agent Skills format. `SKILL.md` must stay under 500 lines, and its frontmatter must stay valid: `name` matches the folder, and `description` is at most 1,024 characters, written in the third person. Detail belongs in `references/` (one level deep, with a table of contents for files over 100 lines).
- `skills/explain-codebase/scripts/` holds `repo_map.py`, `code_graph.py`, `call_graph.py`, `diagram.py`, `check_refs.py`, `build_site.py` and its renderer `mdlite.py`. They use only the standard library, are read-only towards the repository being explained, and support Python 3.11+.
- `diagram.py` draws the diagrams. After changing its layout or drawing, render a spec in both styles (`--style clean` and `--style sketch`) and look at the SVGs. After changing the Excalidraw or draw.io writers, open the files in Excalidraw and diagrams.net.
- `skills/explain-codebase/assets/site/` is the HTML edition's template, CSS and JavaScript (no build step, no dependencies). After changing it, rebuild a site with `build_site.py`, open it in a browser, and check diagrams, the code panel, search, tooltips, both themes and a phone-width layout.
- `skills/explain-codebase/assets/video-kit/` is the optional video toolkit. `speech.py`, `render.py`, `build.py`, `qa.py` and `tts.py` are typed and tested. `explainer.py` and `scenes.py` are Manim code, so they are linted but not type-checked.
- `install.py` is the cross-agent installer: standard library only. When adding an agent, cite where its documentation lists its skill folders.
- `.claude-plugin/` holds the Claude Code plugin and marketplace manifests. Keep their `version` in step with `pyproject.toml`.

## Before you commit

```bash
uv sync
uv run ruff format . && uv run ruff check .
uv run mypy
uv run pytest
```

All four must pass. When you change the video kit, also render its starter end to end in a Python 3.12 environment with the kit's `requirements.txt`, and look at the contact sheets (see `assets/video-kit/README.md`). When you change `SKILL.md` or the references, run `python skills/explain-codebase/scripts/check_refs.py .`; every link must resolve.

## Style

- Python: small pure functions, I/O at the edges, full type hints, `pathlib`, no `print` in library code (use `logging`), narrow exceptions, constants that explain their value.
- Documentation: plain words, short sentences, second person. Name every file and command exactly.
- Keep the skill agent-neutral: no instructions that only work in one agent, unless they are marked as such.
