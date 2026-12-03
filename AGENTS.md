# Agent entrypoint

Read README.md for source setup and the separately downloaded game layout, then
AGENT_GUIDE.md and skills/pvz-mcp-playbook/SKILL.md before controlling the game.
Read only the relevant mode references. The active backend is app/legacy_native.py;
do not launch app/pvz.py directly as a replacement for this build's adapter.

Keep proprietary game assets, profiles, local config, receipts, runtime binaries,
node_modules and generated play logs out of commits. The game is distributed
separately through the README's cloud link. Preserve upstream license notices.

Run `npm ci --ignore-scripts` and `python scripts/run_checks.py` for source checks.
`python agent_cli.py tools` is a protocol/schema probe and does not need a running
game. `doctor` checks local files. Gameplay probes require an explicitly chosen
matching game; preserve an existing board and pause before analysis or edits.
Never import normal_play.py: it is a CLI with side effects. `--inspect-start`
starts/selects a board, and `--retry` abandons one. Do not use either as a routine
packaging test. Do not resume play merely because a test passed.

Before retrying a real defeat, inspect failure_review_required and recent waves,
record the cause, change the plan, then retry within the user's requested scope.
One decision-maker at a time; automatic looping is not a substitute for review.
State the limited validation performed; historical profile completion is not a
new clean-save playthrough. Do not claim endless mode is solved.
