# Agent entrypoint

Before controlling the game, read `README.md` first for source setup and the directory layout of the separately downloaded game, then read `AGENT_GUIDE.md` and `skills/pvz-mcp-playbook/SKILL.md`. Load only the reference guide for the specific game mode you are playing. The active backend for this build is `app/legacy_native.py`; do not launch `app/pvz.py` directly as a substitute adapter.

Keep proprietary game assets, profiles, local config, receipts, runtime binaries,
node_modules and generated play logs out of commits. The game is distributed
separately through the README's cloud link. Preserve upstream license notices.

Run `npm ci --ignore-scripts` and `python scripts/run_checks.py` to check the source. With the game closed, `python agent_cli.py tools` can still list the MCP schemas, and `doctor` can check local files.

For live checks, select a matching game explicitly. Preserve the current board and pause before analysis or edits. Run `normal_play.py` as a CLI. Importing it has side effects. Avoid `--inspect-start` (starts or selects a board) and `--retry` (abandons it) during packaging tests. A passing test does not authorize resuming play.

Before retrying after an actual defeat, inspect the `failure_review_required` event and recent wave logs, document the root cause, adjust your strategy accordingly, and retry only within the scope requested by the user. Enforce a single decision-maker at a time, and never use unattended retry loops as a substitute for failure analysis. Clearly state the exact, limited scope of validation you performed: a completed historical save profile does not prove a fresh clean-save playthrough, and endless mode must not be claimed as solved.
