# agentic-process

This repository is the **`aep` Claude Code plugin**: the Agentic Engineering Process (AEP), a portable process for building software mostly with AI agents. Here you change the process itself; projects that *use* it are separate repositories.

## Layout
- `plugins/aep/process/PROCESS.md`: the normative process (stages, rules C01–C16). Skills implement it; when they disagree, PROCESS.md wins.
- `plugins/aep/docs/PLAYBOOK.md`: the reasoning (v0.2). Not normative.
- `plugins/aep/skills/<name>/SKILL.md`: the `/aep:<name>` commands. `agents/`: subagents. `lenses/`: review checklists.
- `plugins/aep/hooks/`: `guard.py` (PreToolUse, C09–C10) and `stop_gate.py` (Stop, C08). Both do nothing outside projects with `process/config.json`.
- `plugins/aep/scripts/`: copied into projects as `scripts/process/` by `/aep:frame`.
- `plugins/aep/templates/`, `plugins/aep/profiles/<stack>/`: files copied into projects.
- `README.md`, `GETTING-STARTED.md`, `START-HERE.md`, `SETUP.md`: human docs. `CHANGELOG.md`: one entry per version.
- `tests/`: stdlib `unittest` tests for the hooks, scripts and package consistency.

## Commands
- Tests: `python3 -m unittest discover -s tests` (needs PyYAML for the doc-drift tests)
- The plugin is installed from this folder (directory marketplace `agentic-process`), so edits take effect in a **new** Claude Code session.

## Rules for changes
- Work on `feat/`, `fix/` or `chore/` branches from `develop`; open PRs into `develop`. A human merges; `develop` → `main` is a release PR.
- Every change to `hooks/` or `scripts/` comes with a test in `tests/`. Show the test failing before the fix where practical.
- Hooks and scripts: Python 3.9+, standard library only (PyYAML only in `doc_drift.py`). They run on macOS, Linux and Windows (Git Bash).
- Keep one fact in one place. When you change a stage, rule ID or section in PROCESS.md, update every skill, template and human doc that cites it; `tests/test_plugin.py` checks stage numbers and the rule range.
- A release bumps `version` in `plugins/aep/.claude-plugin/plugin.json` and `process_version` in `plugins/aep/templates/config.json`, and adds a CHANGELOG entry with upgrade notes. Tag `vX.Y.Z` on `main` after the release PR merges.
- Process changes should cite the metric or incident behind them (PROCESS.md section 10). Changes made without evidence from a real project should say so in the CHANGELOG.
- Write plainly: short sentences, British spelling, no marketing words. Match the existing documents' tone.
