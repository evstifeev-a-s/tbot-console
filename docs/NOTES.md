# Notes — external facts and lessons

Facts the code cannot show: how outside systems behave, and why some code looks the way it does.
Grep it; a "why" here guards code that looks needlessly odd.

## IBKR: accounts, sessions, data

- The TWS API reaches IBKR only through a running TWS or IB Gateway (`IBKR_HOST`); there is no
  API key. Ports: `config.PORTS`. The trader checks the port because the port, not `server_type`,
  decides which TWS the socket reaches; the main gate is the account itself.
- A login is paper only when every account in `managedAccounts()` starts with `D` (`DU…` paper,
  `DF…` paper advisor). Error 10141: the paper-trading disclaimer was not accepted.
- A read-only session (the `IBKRConfig` default) makes IB itself reject order entry. "Read-Only
  API" in TWS/Gateway answers a new order with 321, which ib_async marks `ValidationError`.
- Without a data subscription IB returns nothing on a live-feed request, hence the delayed default
  (`DELAYED_FROZEN`, type 4); set `IBKR_MARKET_DATA_TYPE=1` once subscribed. Delayed data has no
  depth and no tape.
- A paper account has no data subscriptions of its own: real time on paper needs the US equities
  subscription on the live account plus market-data sharing to the paper account (Account
  Management, paper account settings). Depth needs its own: Nasdaq TotalView (`@ISLAND`), NYSE
  OpenBook.
- IB marks an absent bid/ask with `-1` and an unreceived tick with `NaN` (both become `None`); a
  genuine `0.0` (expired option, worthless bid) is kept. Never test a price with `if price:`.
- `whatToShow`: FX rejects `TRADES` and needs `MIDPOINT`.
- History duration's smallest unit beyond a day is a whole day: the last 120 one-minute bars
  download the full day, so a refresh passes `since=`. A request for more bars than IB serves
  returns what fits; check `len()`.
- An index, future, future option or continuous future must be routed (`@EXCHANGE`), or
  qualification fails with 200; IB will not SMART-route an index. `reqContractDetails` may return
  several matches; `qualify` takes the first with a warning. The trading class must round-trip,
  or a weekly option (`SPXW`) re-qualifies as the monthly.
- Codes that read differently than they look: 162 is a catch-all of the history service (no data,
  pacing violation, session from another IP, scanner cancelled), so the message is read, not the
  code; 492 on a scan is an OTC warning, a refusal only when no row came; 10090 (partly
  subscribed) ends an ib_async snapshot; 165, 10167 and 2100–2199 are notices; 317 resets the depth
  book. Stream refusal readings (`streams.STREAM_REFUSALS`) come from IB's error reference and are
  confirmed only by the integration suite.
- Limits: a scan serves at most 50 rows and IB tolerates about 10 concurrent scanner subscriptions;
  3 depth plus tick-by-tick streams at once by default (quote boosters add more), counted across
  every client of the login; historical ticks at most 1000 per request, stamped to the whole second;
  historical pacing about 60 requests per 10 minutes.
- The scanner catalogue (`reqScannerParameters`) is several MB of XML. Its shape comes from IB's
  documented schema and only `test_scanner_vocabulary_parses` against a gateway confirms it. It is
  parsed with `ElementTree` and DTDs are refused; the source is the loopback gateway, so no
  `defusedxml`.

## IBKR: orders

- Only the API client id that placed an order can change or cancel it, and a gateway gives a client
  id to one connection at a time. The trading process needs its own constant `IBKR_CLIENT_ID`;
  tests use `IBKR_TEST_CLIENT_ID` (default 9917), or they would knock a running unit off the
  gateway. After a restart under the same id ib_async syncs the open orders.
- IBKR documents a bracket as one parent with a target and a stop in one OCA group; more children
  under one parent is undocumented. So several targets are several independent brackets
  (DECISIONS 2026-10-15). Not yet checked on a paper gateway whether per-pair OCA groups under one
  entry stay apart; if they do, one entry would do.
- A bracket's target and stop wait as `PreSubmitted` until the entry fills.
- IBKR does not trigger a market stop on a US stock outside regular hours (warning 2109), so
  `outside_rth` allows only limit and stop-limit orders. From IBKR's docs;
  `test_ib_ignores_outside_rth_on_a_stop_market_order` confirms it once order tests are allowed.
- `reqGlobalCancel` cancels every order of the account, other clients' and manual ones: never expose
  it.

## ib_async quirks

- With the default `RaiseRequestErrors = False` a failed request returns empty and the error goes
  only to `errorEvent`. The client listens per call (`RequestErrors`) instead of flipping the
  switch, which is global and would fail a whole multi-contract snapshot on one refused contract.
  ib_async counts 321 as a warning.
- Request methods raise `ConnectionError("Not connected")` at once while the gateway is down, so
  every request starts inside the client's error mapping.
- `domBids`/`domAsks` overwrite by row number on insert and delete and leave stale rows; the client
  replays `domTicks` with the TWS API's shift semantics.
- One `Ticker` per contract (`conId`) is shared by quotes, depth and tape; each watch reads only its
  own part of a batch. Tick-by-tick `time` is replaced with arrival time.
- One pending answer per request name (open orders, positions, scanner parameters, depth exchanges):
  an overlapping second request orphans the first caller's answer, so each runs under a lock.
- For an error on an existing order ib_async sets the status to `Cancelled` even when IB refused
  only the change and the order still works; `modify` puts the status back.
- `ScannerSubscription` marks unset bounds with sentinels (`UNSET_DOUBLE`/`UNSET_INTEGER`), not
  `None` or 0: set only the fields a request names.

## Process control and the console

- psutil's `create_time()` follows clock steps (boot time on Linux, a shift since import on macOS);
  the console then saw its own processes as exited. Identity uses the kernel start mark. State files
  older than 1.4.1 have no `start_mark` and are compared by `create_time`.
- An asyncio subprocess transport SIGKILLs the child on close, hence `Popen(start_new_session=True)`.
- `caffeinate` execs the command in the same pid, so the pid stays the bot's.
- psutil raises `SystemError` on macOS for some processes: treated as unreadable, never fatal.
- Windows upper-cases environment names, so env keys are matched upper-case.
- The console's HTTP client and the readiness probe ignore proxy settings: `HTTP_PROXY`/`ALL_PROXY`
  or the macOS system proxy would route loopback calls to a proxy, and a SOCKS `ALL_PROXY` without
  `socksio` fails every call.
- The proxy forwards any `/api/<id>/…` path rather than an endpoint list: a list would make every
  new unit endpoint a console release; targets are loopback ports from the manifests.
- The live-trading switch is keyed by unit id: a renamed unit starts with it off and the old entry
  stays in `config/live_trading.json`.

## CI and tooling

- The Python CI jobs run on `windows-latest` only, where every process-control test skips; macOS
  runs are local and the `@linux` tests in `test_procs.py` run in no CI job. mypy on Windows
  type-checks a POSIX-only call (`fcntl.flock`) only behind a `sys.platform` check; a bare one
  failed CI on 2026-10-07.
- `mimetypes` reads OS tables: on the Windows runner `.js` came back `application/javascript` and a
  test failed (2026-10-07), so `app.py` pins `text/javascript`.
- Text files rely on Python 3.15's UTF-8 default (PEP 686): manifests and state JSON are read, and
  the Cyrillic audit line written, without `encoding=`; `requires-python >= 3.15` is load-bearing.
  `scripts/*.py` run under a bare `python3` (git hooks get `/usr/bin/python3` 3.9), so they keep
  explicit encodings and py39 syntax.
- The vendored lightweight-charts file is pinned by an SRI hash in `index.html`: a new file without
  a new hash breaks every unit chart.
- `node --test` exits 0 when its glob matches nothing (or a symlinked folder it skips);
  `require-tests.mjs` fails the run when no test ran.
- CI downloads uv from GitHub; a job that fails with 504 there is re-run with
  `gh run rerun <id> --failed`.
