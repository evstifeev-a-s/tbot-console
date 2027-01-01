# AGENTS.md

## Operator

The operator reads nothing in this repository; whatever he needs goes into the chat reply. Reply in
Russian, terse, plain language.

## What this is

The platform that strategies and monitors from other repositories (unit repos) run on: the console
`tbot-web`, process control `tbot`, the IBKR connector and a few shared libraries. Unit repos pin it
by git tag. `CLAUDE.md` only imports this file.

Grep these, don't read them whole:
- `docs/CONSOLE.md`: the contract unit repos rely on (manifest, env keys, service protocol, UI
  helpers, compatibility) and the procedures for running the console.
- `docs/NOTES.md`: external facts (IBKR, ib_async, CI) and the reasons behind odd-looking code.
- `docs/DECISIONS.md`: the operator's decisions with his words; `docs/GLOSSARY.md`: his words.

Non-obvious paths: `tests/fixtures/unit_repo/` is a fictional unit repo, the template for a new one;
`tests/unit/control/fixtures/env_golden.json` pins what live processes receive.

## Rules

- Unit-agnostic: no name, id, env prefix, port, module or page of a real unit repo anywhere here,
  tests and fixtures included; use fictional units (`alpha`, `beta`, `demo`). Search the diff for
  real unit names before finishing. Why: the platform is shared, the strategies are not
  (DECISIONS 2026-09-26).
- A module joins the platform only when a second repo needs it, never for a hypothetical one:
  whole, with its tests, in one release, with the consumer's import rename. Exception: all IBKR code lives in `connectors/ibkr/`
  even for one unit (DECISIONS 2026-10-15).
- Only `IBKRTrader` places, changes or cancels orders; `IBKRClient` stays read-only. Without the
  live-trading switch the trader reaches a paper account only. The switch
  (`IBKR_ALLOW_LIVE_TRADING`) is set by the console per unit, for its trading processes, never from
  an env file or a manifest. Why: orders reach real money only when the operator turns it on.
- Integration tests that send orders (`IBKR_PAPER_ORDER_TESTS=1`) reach a broker account: run
  them only on the operator's yes in chat, only against a paper gateway.
- Process control is a contract with live trading processes; never weaken it: no SIGKILL for a
  trading process, one operation per process at a time, children in their own session, identity
  by pid + kernel start mark + cwd, an allowlisted child environment, loopback-only services, a
  restart that checks before it stops anything.
- Never run the console against a real unit repo on this machine: a folder next to this one may
  hold a live trading process. Use the fixture (Commands) or a throwaway copy, never port 8420.
- Start, stop or restart nothing live (the console on 8420, a unit's processes) without the
  operator's yes in chat: hedged positions depend on them.
- CI holds no secrets: anyone with write access could print them from a workflow. Tests that need
  keys live in the consumer repo (DECISIONS 2026-09-26).
- Operator-facing text (pages, `tbot` output, status texts) is plain Russian, selectable, with
  plain tooltips and one colour per chart line (DECISIONS 2026-07-29); never «юнит».
- Comments: match the surrounding code.
- Propose, don't slip in, changes to this file, hooks or `.github/workflows/*`: they gate every
  later change.

## Releases and tags

- Within a major nothing in the `docs/CONSOLE.md` contract is removed or changed; adding is a
  minor, a fix a patch. A console lists a root whose `.venv` holds another major as broken.
- Release: bump `version` in `pyproject.toml` and the tag in `tests/fixtures/unit_repo/pyproject.toml`
  (a test pins them together), `uv lock`, commit, lightweight `git tag vX.Y.Z` on the release or
  merge commit in `main`. Push `main` only when asked; push the tag only on his «тегай», right after
  `main`.
- A release PR names any change to `__init__.py`, `control/__init__.py`, `control/logs.py`, `core/`
  or `analysis/`: running trading processes import that code, so unit repos run their pre-deploy
  checks.
- Co-developing: `uv run --with-editable ../tbot-console <cmd>` in the unit repo overlays this
  checkout for one command; after `tbot ui-links` run that way, plain `uv run tbot ui-links` goes
  back. Release here and bump the tag there before the unit PR merges.

## Commands

```bash
uv sync --locked --all-groups --all-extras && npm ci
uv run ruff check --fix src/ tests/ && uv run ruff format src/ tests/
TBOT_ROOT=tests/fixtures/unit_repo TBOT_WEB_PORT=18420 uv run tbot-web   # demo console
```

## Definition of done

1. `tools/check` passes; what it runs is in `checks.toml`. Without the shared checks, as on another computer:
   `uv run pytest tests/unit`, `uv run mypy src/`, `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`;
   if `web/static/` changed, `npm test`, `npm run test:coverage`, `npm run typecheck`, `npm run lint`,
   `python3 scripts/check_innerhtml_baseline.py`; if the shell, a route or the registry changed, `npx playwright test`.
2. A change to the unit repo contract updates `docs/CONSOLE.md` in the same commit.
3. Commit to the task's branch, made with `git switch -c <b> --no-track origin/main`. Push and open
   PRs only when asked.
