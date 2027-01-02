from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from importlib import resources
from pathlib import Path

from tbot_console.control import live, ops, paths, procs, state
from tbot_console.control.manifest import UnitManifest
from tbot_console.control.registry import Registry, load_registry
from tbot_console.control.status import duration

KIND_ORDER = frozendict({"system": 0, "strategy": 1, "monitor": 2})
UI_LINKS = (
    "js/api.js",
    "js/dom.js",
    "js/util.js",
    "js/tooltip.js",
    "js/chart.js",
    "js/globals.d.ts",
    "js/units/contract.d.ts",
    "js/require-tests.mjs",
)


class CliError(Exception):
    pass


def _targets(registry: Registry, raw: str) -> list[tuple[UnitManifest, str]]:
    unit_id, _, proc = raw.partition(":")
    unit = registry.get(unit_id)
    if unit is None:
        known = ", ".join(u.id for u in registry.units) or "нет ни одного описания"
        raise CliError(f"не знаю «{unit_id}». Есть: {known}")
    if proc:
        if proc not in unit.processes:
            names = ", ".join(unit.processes)
            raise CliError(f"у «{unit.id}» нет процесса «{proc}». Есть: {names}")
        return [(unit, proc)]
    return [(unit, name) for name in unit.processes]


def cmd_ps(registry: Registry) -> int:
    rows = [("что", "процесс", "состояние", "pid", "работает", "замечание")]
    for unit in sorted(registry.units, key=lambda u: (KIND_ORDER[u.kind], u.order, u.id)):
        for proc in unit.processes:
            view = state.process_view(registry.base(unit), unit, proc)
            rows.append(
                (
                    unit.id,
                    proc,
                    view["label"],
                    str(view["pid"] or ""),
                    duration(time.time() - view["since"]) if view["since"] else "",
                    str(view["problem"] or _restart_hint(view)),
                )
            )
    widths = [max(len(row[i]) for row in rows) for i in range(5)]
    for row in rows:
        cells = [row[i].ljust(widths[i]) for i in range(5)]
        print("  ".join([*cells, row[5]]).rstrip())
    for broken in registry.broken:
        print(f"ОШИБКА в {broken.file}: {broken.error}")
    return 0


def _restart_hint(view: dict[str, object]) -> str:
    switch = view.get("live_trading")
    return live.RESTART_HINT if isinstance(switch, dict) and switch.get("restart") else ""


def _switch_line(unit: UnitManifest, current: dict[str, object]) -> str:
    if not current["enabled"]:
        return f"{unit.id}: заявки идут только на бумажный счёт (переключатель выключен)"
    via = live.VIA_NAMES.get(str(current["via"]), "")
    when = f", включён {current['changed_at']} {via}".rstrip() if current["changed_at"] else ""
    return f"{unit.id}: разрешены заявки на ЖИВОМ счёте — на реальные деньги{when}"


def cmd_live(home: Path, registry: Registry, target: str, action: str) -> int:
    if ":" in target:
        raise CliError(
            "переключатель действует на всю стратегию: tbot live <стратегия> on|off|status"
        )
    unit = _targets(registry, target)[0][0]
    if not unit.trading:
        raise CliError(f"«{unit.id}» не ставит заявки — переключатель живой торговли ему не нужен")
    if action == "status":
        current = live.state(home, unit.id)
    else:
        current = live.change(home, unit.id, action == "on", "cli")
    print(_switch_line(unit, current))
    base = registry.base(unit)
    for proc in unit.processes:
        if not unit.trades(proc):
            continue
        view = state.process_view(base, unit, proc)
        if _restart_hint(view):
            print(f"{unit.id}:{proc}: {live.RESTART_HINT}: uv run tbot restart {unit.id}:{proc}")
        elif action != "status" and view["state"] != "running":
            print(f"{unit.id}:{proc}: действует со следующего запуска")
    return 0


def _run(
    base: Path,
    unit: UnitManifest,
    proc: str,
    action: str,
    op_id: str | None = None,
    pid: int | None = None,
) -> int:
    operation = ops.Operation(base, unit, proc, action, op_id or ops.new_op_id())
    return operation.execute(pid)


def _without_named_only(
    pairs: list[tuple[UnitManifest, str]], action: str, target: str
) -> list[tuple[UnitManifest, str]]:
    if ":" in target:
        return pairs
    kept = []
    for unit, proc in pairs:
        if unit.processes[proc].places_orders:
            print(
                f"{unit.id}:{proc}: ставит заявки — команды на всю стратегию его не трогают: "
                f"uv run tbot {action} {unit.id}:{proc}"
            )
        else:
            kept.append((unit, proc))
    return kept


def cmd_action(registry: Registry, action: str, target: str) -> int:
    pairs = _without_named_only(_targets(registry, target), action, target)
    if action == "stop":
        return max(
            (_run(registry.base(unit), unit, proc, action) for unit, proc in reversed(pairs)),
            default=ops.EXIT_OK,
        )
    for unit, proc in pairs:
        code = _run(registry.base(unit), unit, proc, action)
        if code != ops.EXIT_OK:
            return code
    return ops.EXIT_OK


def cmd_check(registry: Registry, target: str) -> int:
    worst = 0
    for unit, proc in _targets(registry, target):
        if not unit.processes[proc].check:
            print(f"{unit.id}:{proc}: проверка перед запуском не предусмотрена")
            continue
        result = ops.run_check(registry.base(unit), unit, proc)
        print(f"{unit.id}:{proc}: {'проверка пройдена' if result.ok else 'проверка НЕ пройдена'}")
        for line in result.describe():
            print(line)
        if not result.ok:
            print(f"  причина: {result.failures()}")
            worst = 1
    return worst


def _console_url(registry: Registry, codes: dict[tuple[str, str], int]) -> str | None:
    for unit in registry.units:
        if unit.kind != "system":
            continue
        for proc in unit.processes:
            if (port := unit.listen_port(proc)) is not None:
                return None if codes.get((unit.id, proc)) else f"http://127.0.0.1:{port}"
    return None


def cmd_up(home: Path, registry: Registry) -> int:
    if not paths.units_dir(home).is_dir():
        raise CliError(f"в {paths.units_dir(home)} нет описаний — запустите из папки проекта")
    codes: dict[tuple[str, str], int] = {}
    for unit in sorted(registry.units, key=lambda u: (KIND_ORDER[u.kind], u.order, u.id)):
        for proc, spec in unit.processes.items():
            if not spec.autostart:
                continue
            view = state.process_view(registry.base(unit), unit, proc)
            if "start" not in view["can"]:
                print(f"{unit.id}:{proc}: {view['label']}")
                continue
            codes[unit.id, proc] = _run(registry.base(unit), unit, proc, "start")
    if (url := _console_url(registry, codes)) is not None:
        print(f"консоль: {url}")
    return max(codes.values(), default=ops.EXIT_OK)


def cmd_output(registry: Registry, target: str, lines: int) -> int:
    for unit, proc in _targets(registry, target):
        base = registry.base(unit)
        output = state.output_file(base, unit, proc)
        print(f"== {unit.id}:{proc} — {paths.relative(base, output)}")
        for line in ops.tail_lines(output, lines):
            print(line)
    return 0


def _tracked(home: Path, names: tuple[str, ...]) -> list[str]:
    try:
        listed = subprocess.run(
            ["git", "ls-files", "--", *names],
            cwd=home,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return []
    return sorted(listed.stdout.split()) if listed.returncode == 0 else []


def cmd_ui_links(home: Path) -> int:
    tracked = _tracked(home, UI_LINKS)
    if tracked:
        raise CliError(
            "эти файлы лежат в git этого репо, их не заменяю ссылками: " + ", ".join(tracked)
        )
    static = Path(str(resources.files("tbot_console.web") / "static"))
    for name in UI_LINKS:
        source, target = static / name, home / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        try:
            target.symlink_to(source)
            print(f"{name} → {source}")
        except OSError:
            shutil.copyfile(source, target)
            print(f"{name}: копия {source}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tbot", description="Управление стратегиями и мониторами tbot"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ps", help="состояние всех процессов")
    sub.add_parser("up", help="запустить всё, что помечено autostart (торговые боты — никогда)")
    for action in ("start", "stop", "restart"):
        cmd = sub.add_parser(action, help=f"{action} <стратегия>[:<процесс>]")
        cmd.add_argument("target")
    check = sub.add_parser("check", help="проверка конфига и правил безопасности без запуска")
    check.add_argument("target")
    adopt = sub.add_parser("adopt", help="взять под присмотр уже работающий процесс")
    adopt.add_argument("target")
    adopt.add_argument("--pid", type=int)
    output = sub.add_parser("output", help="последние строки вывода процесса")
    output.add_argument("target")
    output.add_argument("-n", "--lines", type=int, default=100)
    hidden = sub.add_parser("_op")
    hidden.add_argument("action", choices=ops.ACTIONS)
    hidden.add_argument("target")
    hidden.add_argument("--op-id", required=True)
    hidden.add_argument("--pid", type=int)
    sub.add_parser(
        "ui-links", help="ссылки на общие файлы консоли в js/ этого репо (для node --test и tsc)"
    )
    switch = sub.add_parser(
        "live",
        help="заявки торговой стратегии на живом счёте: on — разрешить, off — только бумажный "
        "счёт, status — посмотреть",
    )
    switch.add_argument("target")
    switch.add_argument("action", choices=("on", "off", "status"))
    status = sub.add_parser("json", help="состояние в JSON")
    status.add_argument("target", nargs="?")
    return parser


def cmd_json(registry: Registry, target: str | None) -> int:
    pairs = (
        _targets(registry, target)
        if target
        else [(u, p) for u in registry.units for p in u.processes]
    )
    views = [
        {"unit": unit.id, **state.process_view(registry.base(unit), unit, proc)}
        for unit, proc in pairs
    ]
    print(json.dumps(views, ensure_ascii=False, indent=2))
    return 0


def _one_target(registry: Registry, target: str, refusal: str) -> tuple[UnitManifest, str]:
    (unit, proc), *rest = _targets(registry, target)
    if rest:
        raise CliError(refusal)
    return unit, proc


def _adopt(args: argparse.Namespace, _home: Path, registry: Registry) -> int:
    unit, proc = _one_target(
        registry, args.target, "укажите процесс: tbot adopt <стратегия>:<процесс>"
    )
    return _run(registry.base(unit), unit, proc, "adopt", pid=args.pid)


def _op(args: argparse.Namespace, _home: Path, registry: Registry) -> int:
    unit, proc = _one_target(registry, args.target, "_op нужен конкретный процесс")
    return _run(registry.base(unit), unit, proc, args.action, op_id=args.op_id, pid=args.pid)


def _action(args: argparse.Namespace, _home: Path, registry: Registry) -> int:
    return cmd_action(registry, args.command, args.target)


Command = Callable[[argparse.Namespace, Path, Registry], int]
COMMANDS: frozendict[str, Command] = frozendict(
    {
        "ps": lambda _args, _home, registry: cmd_ps(registry),
        "up": lambda _args, home, registry: cmd_up(home, registry),
        "start": _action,
        "stop": _action,
        "restart": _action,
        "check": lambda args, _home, registry: cmd_check(registry, args.target),
        "adopt": _adopt,
        "output": lambda args, _home, registry: cmd_output(registry, args.target, args.lines),
        "ui-links": lambda _args, home, _registry: cmd_ui_links(home),
        "json": lambda args, _home, registry: cmd_json(registry, args.target),
        "live": lambda args, home, registry: cmd_live(home, registry, args.target, args.action),
        "_op": _op,
    }
)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    home = paths.root()
    registry = load_registry(home)
    command = COMMANDS.get(args.command)
    if command is None:
        return 2
    try:
        return command(args, home, registry)
    except (CliError, procs.EnvPolicyError) as e:
        print(f"tbot: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
