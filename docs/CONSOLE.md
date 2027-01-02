# Console — the unit repo contract and procedures

What a unit repo relies on and cannot see from its own code, and the steps an agent follows when it
runs the console for the operator. Code wins over this file; `tests/fixtures/unit_repo/` (the
fictional monitor `demo`) is the working template.

## Unit repo contract

Within a major version nothing below is removed or changed (adding is a minor).

**Layout.** Manifests in `config/units/<id>.json`, a service module, an optional UI in
`js/units/<ui>/`, `tbot-console` (or `tbot-console[ibkr]`) pinned by git tag. Do not name a console
script `tbot` or `tbot-web` and put no files under `tbot_console/`: the platform owns those names
and no check enforces it.

**Manifest** (`control/manifest.py`, unknown keys refused). Unit: `id` (file name, URL segment and
`/api/<id>` prefix), `kind` `strategy|monitor`, `title`, `glyph`, `sub`, `order`, `ui` (folder under
`js/units/`), `legacy_pages` (old top-level page names the console redirects to this unit),
`places_orders`, `api` `{process, port}` (the service the console proxies to on 127.0.0.1),
`env_files_ignore`, `env_files_only`, `processes`. Process: `title`, `module` (run as
`<repo .venv python> -m <module> <args>`), `args`, `env`, `env_files`, `keep_awake` `idle|system`
(macOS `caffeinate`), `autostart` (`tbot up`), `stop_timeout_s`, `check`, `places_orders`, `confirm`
(the console asks before any action), `ready` `{kind: http|descriptor|alive, timeout_s, port}`.

**Trading process** = `check: true` and `places_orders` on the process or the unit. The manifest is
refused unless: a `places_orders` process has `check: true`; in a `places_orders` unit every process
but the `api` one has `check: true`; no trading process autostarts; every non-`TBOT_` `env` key of
such a process has its prefix in `env_files_ignore.prefixes` (so `.env` cannot override it). A
whole-unit `tbot start|stop|restart <id>` leaves out a process with its own `places_orders` and
prints the command that reaches it. A trading process is never SIGKILLed: a stop past
`stop_timeout_s` leaves it `stuck`.

**`--check`.** `python -m <module> --check` exits 0 and prints, as its last JSON line,
`{"ok", "summary", "checks": [{"id", "ok", "detail"}], "identity": {"lock", "descriptor",
"lock_holder"}}`. A failed check refuses a start; on restart it runs before the stop. A lock held
by another pid means `tbot adopt`, never a second bot.

**Environment a process gets**, in order: the OS allowlist (PATH, HOME, USER, LOGNAME, SHELL,
locale, TMPDIR, TZ); its `env_files` (paths inside its own repo) minus the dropped keys; the
manifest `env`; `IBKR_ALLOW_LIVE_TRADING=true` for a trading process whose unit's live-trading
switch is on; `TBOT_PORT`, `TBOT_UNIT`, `TBOT_ROOT` (its repo), `PYTHONUNBUFFERED`,
`PYTHONFAULTHANDLER`. The console's own environment is not inherited.

**Env-key policy.**
- Manifest `env`: only `TBOT_*` or wiring keys ending in `_HOST`, `_ALLOWED_HOSTS`, `_CONFIG_PATH`,
  `_CONFIG_DIR`, `_DATA_DIR`; never a name ending in `TOKEN`/`SECRET`/`PASSWORD`/`PASSWD`/`KEY`; no
  ports (`TBOT_PORT` comes from the manifest). Secrets live in env files, trading settings in the
  strategy config.
- Dropped from env files: `env_files_ignore` of every manifest in the repo (one union per repo,
  read raw, so a refused manifest still counts) plus the platform's `IBKR_ALLOW_LIVE_TRADING`,
  `IBKR_WRITABLE`, `TBOT_WEB_HOST`, `TBOT_WEB_ALLOWED_HOSTS`; matched upper-case. `TBOT_*` cannot
  be ignored. `env_files_only` then keeps only the admitted keys, for that unit alone.
- Fails closed: an unreadable manifest or env file fails every start and restart before anything
  is stopped (`error_code: env_policy`).
- A process under `tbot` (`TBOT_UNIT` set) never rereads `.env`. A hand start loads it through
  `procs.load_env_file("<id>")` or `service.serve(..., unit="<id>")`, filtered the same way.

**Service protocol.** `GET /api/<id>/health` (cheap, never touches data) and
`GET /api/<id>/status` → UnitStatus `{"v": 1, "tone", "headline", "metrics", "problems",
"updated_at"}`, plain Russian, computed on the server, under 200 ms. Build it with
`control.service.unit_app`/`serve` (loopback-only bind and Host check, security headers) and
`control.status`.

**UI.** `js/units/<ui>/index.js` exports `createUnitUi(sdk)` (contract:
`web/static/js/units/contract.d.ts`) and optionally `stylesheet`. It imports the shared helpers by
relative path (`../../api.js`, `../../dom.js`, `../../util.js`, `../../tooltip.js`,
`../../chart.js`); the browser resolves them to the platform's files. A unit stylesheet prefixes every selector with the unit's
own class, never redefines `:root` tokens and adds no `innerHTML` sinks (build with `h()`/`el()`,
`esc()`). Hints go in `data-tip`: native `title` is slow, self-dismisses and does not wrap Russian
sentences. Charts use the vendored `LightweightCharts` global with `attributionLogo: false`; the
shell's sidebar carries the TradingView attribution link instead, so keep it.

**`tbot ui-links`** (run in the unit repo) symlinks `js/api.js`, `js/dom.js`, `js/util.js`,
`js/tooltip.js`, `js/chart.js`, `js/globals.d.ts`, `js/units/contract.d.ts`, `js/require-tests.mjs`
to the installed package's `web/static/` files, so node, tsc and biome resolve the paths the browser
uses. It refuses if git tracks any of them; the unit repo git-ignores exactly those eight. Where a symlink fails
(Windows without developer mode) it copies: rerun after every platform upgrade. Running a repo does
not need it. A new helper is added to `control.cli.UI_LINKS` in a minor; renaming or removing an
exported helper is a major.

**Contract tests.** One test running the `tbot_console.testing` helpers over the repo is enough.

**Compatibility.** The contract also covers the `tbot` commands (exit codes: 0 done, 1 failed, 2
bad arguments or a refusal, 3 another operation holds the process) and the public API of `core`,
`analysis`, `connectors.ibkr`. The console lists a root as broken when its `.venv` is missing, has
no `tbot-console` or holds another major; the fix is to bump the tag there and `uv sync`.

## Home and roots

**Home** is the unit repo `tbot` and the console run from. It holds `config/units/` and the
git-ignored `config/workspace.json` (`{"roots": ["../<folder>"], "console_port": 8420}`, unknown
keys refused) and `config/live_trading.json`. Claim order: the built-in `console` → home → roots;
the first claimant keeps a unit id, port and UI name, later ones are listed broken. Each unit runs
from its own repo: its `.venv` python, cwd, env files, `run/`, `logs/`. Run every `tbot` command
from home as `uv run --no-sync tbot …` or `.venv/bin/tbot …`: plain `uv run` re-syncs the live
`.venv` first.

## Procedures

### After a reboot

Long-running processes must be started by launchd: one started from a Claude desktop-app session
dies when the app quits, even `nohup`/`setsid` reparented to ppid 1 (2026-11-25). What survives is
a one-off LaunchAgent plist (`RunAtLoad` and `AbandonProcessGroup` true, home as working directory)
or a process started by a launchd-started console. launchd jobs cannot read `~/Documents` (TCC).

1. As a launchd job from home: `uv run --no-sync tbot up` (every `autostart` process, console first).
2. Trading processes never autostart: check each one's state, then start it through the console or
   a launchd job running `uv run --no-sync tbot start <id>:<proc>`.

The console alone: a launchd job running `uv run --no-sync tbot start console`. A stopped console
cannot be started from its own page. Restart: `tbot restart console:web` from home, as a launchd
job when run from an app session.

### Connect, update, disconnect a root

- Connect: clone next to home, `uv sync --locked`, copy `.env.example` to `.env` (the keys are the
  operator's to fill), add `../<folder>` to `roots`. Its units appear within ~15 s, no restart.
- Update: pull only code the operator accepted; `uv sync` if dependencies changed (the console never
  syncs a root); keep every root on home's major.
- Disconnect: stop its processes first (`tbot stop <id>`, plus `<id>:<proc>` for each process with
  its own `places_orders`), then remove it from `roots`. Removing a root stops nothing.

### Expose the console beyond loopback

Under `tbot` the console listens on loopback and takes no address from `.env`. To reach it from
another machine set `TBOT_WEB_HOST`, `TBOT_WEB_ALLOWED_HOSTS`, `TBOT_WEB_PORT` and `TBOT_WEB_TOKEN`
in home's `.env` and start it by hand: `uv run --no-sync tbot-web`. The token is required for a
non-loopback bind; the page asks for it once.

## Trust model

- A root's processes run as the operator's OS user: they can read any of his files, other repos'
  `.env` included, and reach the broker themselves. The console only withholds other repos' env
  files. Connect and update only reviewed code.
- There is no read-only console mode: a shared screen, a tunnel or an exposed console hands whoever
  sees it the start and stop buttons (checked 2026-11-13).
- For a unit that only reads from IBKR, turn on "Read-Only API" in IB Gateway or TWS.
