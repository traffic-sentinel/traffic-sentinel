# CLAUDE.md: Traffic Sentinel session rules

Read `planning/STATUS.md` for the current state and next steps, and
`planning/ROADMAP.md` for direction.

Tests: `~/.venvs/ts312/bin/python -m pytest -q` and `~/.venvs/ts312/bin/ruff check .`

## Rules

- **No invented numbers.** Every figure about a real place has a source, or is not
  shown. When data is too thin, return `NOT_ENOUGH_DATA`.
- **No personal data**, in code, tests, fixtures, logs or commits.
- **Never imply endorsement.** Cities on the map are open-data areas, not
  customers. `enrolled` means a council has really signed up.
- **Live data.** Prefer a source that refreshes itself over a file. Show its age.
- **Respect sources.** Follow licences, terms, robots.txt and rate limits.
- This repository is **public** and has four contributors. Changing the licence,
  the team list or the history needs all of them.
- One branch and one worktree per piece of work. Never push to `main`.
- Stage files by name. Check `git diff --cached` before every commit.
- Never commit `.env`, databases, keys, video or council records.
- Spending needs Keith's approval and a line in `planning/BUDGET.md`.
- Write documents in short, plain sentences. Say what is not verified.
