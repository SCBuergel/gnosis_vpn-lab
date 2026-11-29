"""Driver for the reply-set floor test (hoprnet#8778): synchronised downloads on chosen clients
of a gnosis_vpn-bench run, with the path planner's candidate floor set per client. Derived from
../por-classes/drive.py.

Run with the bench's interpreter from the bench checkout:
  .venv/bin/python ~/vpn-lab3/repro/reply-set-floor/drive.py RUN COMMAND ...

  setup TARGET                  set log levels, restart, connect all, start recorders
  floor VALUE CLIENTS           set min_paths_anonymity_floor on the listed clients, restart, reconnect
  planner SETTINGS CLIENTS      set [connection.path_planner] keys, e.g. min_paths_anonymity_floor=0,return_path_weight_temper=1.0
  install DIR CLIENTS           replace gnosis_vpn-root, -worker and -ctl by the builds in DIR, restart
  variant NAME CLIENTS          write NAME (stock, rank, sticky, ...) to /etc/gnosisvpn/planner-variant, restart, reconnect
  rec                           (re)start the recorders on all clients
  passes LABEL N CLIENTS [--deadline S] [--reconnect CLIENTS] [--gap S] [--solo]
  connect TARGET CLIENTS        (re)connect the listed clients to another exit
  collect                       copy recorder output and worker logs into RUN/data/classes/

CLIENTS is a comma list such as client1,client2. Every download lands in
RUN/data/classes/<LABEL>/pass<NN>-<client>.json in the bench's rung format, and one
line per download goes to RUN/data/classes/summary.tsv.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gvpn_bench.host import read_file, run_script, write_file
from gvpn_bench.profiles import load_target
from gvpn_bench.remote.connect import connect_to, disconnect, vpn_for, wait_running
from gvpn_bench.remote.inventory import host_for, load_inventory
from gvpn_bench.remote.provision import REMOTE_DIR
from gvpn_bench.runs import load_user_config, open_run

HERE = Path(__file__).parent
REC_DIR = "/root/por-rec"
# Every client: the planner's rebuilds, and from the selector of the patched build every candidate
# before the cut (see ../reply-set-fix/cut-variants.diff).
DEBUG_CLIENTS: set[str] = set()
LOG_FULL = "debug"
LOG_LIGHT = "info,hopr_transport::path::planner=debug,hopr_transport::path::selector=debug"

SET_FLOOR = r"""
python3 - "$1" <<'PY'
import re, sys
path = "/etc/gnosisvpn/config.toml"
text = open(path).read()
new, n = re.subn(r"(?m)^min_paths_anonymity_floor\s*=.*$", f"min_paths_anonymity_floor = {int(sys.argv[1])}", text)
if n != 1:
    sys.exit(f"expected one min_paths_anonymity_floor line, found {n}")
open(path, "w").write(new)
PY
systemctl restart gnosisvpn
sleep 3
grep ^min_paths_anonymity_floor /etc/gnosisvpn/config.toml
"""

SET_LOG = r"""
sed -i "s|^RUST_LOG=.*|RUST_LOG=$1|" /etc/gnosisvpn/gnosisvpn.env
systemctl restart gnosisvpn
sleep 3
grep ^RUST_LOG /etc/gnosisvpn/gnosisvpn.env
"""

START_REC = r"""
systemctl stop por-rec 2>/dev/null || true
systemctl reset-failed por-rec 2>/dev/null || true
chmod +x /root/rec.sh
systemd-run --unit=por-rec /root/rec.sh "$1" "$2" "$3" "$4"
"""


def log(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} {text}", flush=True)


class Ctx:
    def __init__(self, ref: str) -> None:
        self.run = open_run(ref, load_user_config())
        self.profile = self.run.config.profile()
        machines = load_inventory(self.run)
        self.origin = next(m for m in machines if m.role == "origin")
        self.machines = {m.name: m for m in machines if m.role == "client"}
        self.hosts = {name: host_for(self.run, m) for name, m in self.machines.items()}
        self.ping_target = self.run.config.ladder.ping_target
        self.out = self.run.path / "data" / "classes"
        self.out.mkdir(parents=True, exist_ok=True)
        self.state = self.out / "state.json"

    def names(self, text: str) -> list[str]:
        names = sorted(self.hosts, key=lambda n: int(n[6:])) if text == "all" else text.split(",")
        for name in names:
            if name not in self.hosts:
                raise SystemExit(f"no client {name}")
        return names

    def target_address(self) -> str:
        return json.loads(self.state.read_text())["exit_address"]

    def set_target(self, target_name: str) -> str:
        target = load_target(target_name)
        self.state.write_text(json.dumps({"target": target_name, "exit_address": target.exit_address}))
        return target.exit_address


def each(function, names: list[str]) -> dict:
    with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:
        return dict(zip(names, pool.map(function, names)))


def reconnect(ctx: Ctx, name: str, address: str | None = None) -> str:
    host = ctx.hosts[name]
    address = address or ctx.target_address()
    vpn = vpn_for(host, ctx.profile)
    try:
        vpn.ctl("start-client", "30m", timeout_s=45)
    except Exception as error:  # noqa: BLE001 - reported below through the outcome
        log(f"{name}: start-client: {error}")
    wait_running(vpn)
    disconnect(host, ctx.profile)
    checks = [str(ctx.origin.ip), ctx.ping_target]
    # The exit refuses registrations for some minutes after a client was restarted
    # (http_404_register), so keep trying for about 6 minutes.
    for attempt in range(1, 15):
        if attempt > 2:
            time.sleep(20)
        outcome = connect_to(host, str(ctx.machines[name].ip), ctx.profile, address, route_checks=checks)
        took = "-" if outcome.connect_time_s is None else f"{outcome.connect_time_s:.0f} s"
        log(f"{name}: connect attempt {attempt}: {outcome.status} in {took} {outcome.detail[:120]}")
        if outcome.status == "connected":
            break
    with (ctx.out / "connects.jsonl").open("a") as handle:
        handle.write(
            json.dumps(
                {
                    "at": time.time(),
                    "client": name,
                    "status": outcome.status,
                    "exit": address,
                    "connect_time_s": outcome.connect_time_s,
                    "evidence": outcome.evidence,
                },
                default=str,
            )
            + "\n"
        )
    return outcome.status


def cmd_setup(ctx: Ctx, args: argparse.Namespace) -> None:
    address = ctx.set_target(args.target)
    names = ctx.names("all")

    def prepare(name: str) -> str:
        host = ctx.hosts[name]
        level = LOG_FULL if name in DEBUG_CLIENTS else LOG_LIGHT
        result = run_script(host, SET_LOG, [level], timeout_s=60)
        write_file(host, "/root/rec.sh", (HERE / "rec.sh").read_bytes(), mode="700")
        return result.stdout.strip() or result.stderr.strip()[:200]

    for name, text in each(prepare, names).items():
        log(f"{name}: {text}")
    for name, status in each(lambda n: reconnect(ctx, n, address), names).items():
        log(f"{name}: {status}")

    def record(name: str) -> str:
        result = run_script(
            ctx.hosts[name], START_REC, [ctx.ping_target, str(ctx.origin.ip), ctx.profile.worker.user, REC_DIR]
        )
        return "recorders started" if result.ok else result.stderr.strip()[:200]

    for name, text in each(record, names).items():
        log(f"{name}: {text}")


def cmd_rec(ctx: Ctx, _args: argparse.Namespace) -> None:
    def record(name: str) -> str:
        result = run_script(
            ctx.hosts[name], START_REC, [ctx.ping_target, str(ctx.origin.ip), ctx.profile.worker.user, REC_DIR]
        )
        return "recorders started" if result.ok else result.stderr.strip()[:200]

    for name, text in each(record, ctx.names("all")).items():
        log(f"{name}: {text}")


def cmd_connect(ctx: Ctx, args: argparse.Namespace) -> None:
    address = load_target(args.target).exit_address
    for name, status in each(lambda n: reconnect(ctx, n, address), ctx.names(args.clients)).items():
        log(f"{name}: {status}")


SET_PLANNER = r"""
python3 - "$1" <<'PY'
import re, sys
path = "/etc/gnosisvpn/config.toml"
text = open(path).read()
header = "[connection.path_planner]\n"
if text.count(header) != 1:
    sys.exit("expected one [connection.path_planner] section")
for pair in sys.argv[1].split(","):
    key, value = pair.split("=", 1)
    text, n = re.subn(rf"(?m)^{re.escape(key)}\s*=.*$", f"{key} = {value}", text)
    if n == 0:
        text = text.replace(header, header + f"{key} = {value}\n")
open(path, "w").write(text)
PY
systemctl restart gnosisvpn
sleep 3
sed -n '/^\[connection.path_planner\]/,/^$/p' /etc/gnosisvpn/config.toml | grep -v '^#' | tr '\n' ' '
"""


def cmd_planner(ctx: Ctx, args: argparse.Namespace) -> None:
    names = ctx.names(args.clients)

    def apply(name: str) -> str:
        result = run_script(ctx.hosts[name], SET_PLANNER, [args.settings], timeout_s=60)
        return result.stdout.strip() or result.stderr.strip()[:200]

    for name, text in each(apply, names).items():
        log(f"{name}: {text}")
    for name, status in each(lambda n: reconnect(ctx, n), names).items():
        log(f"{name}: {status}")
    with (ctx.out / "floors.jsonl").open("a") as handle:
        handle.write(json.dumps({"at": time.time(), "clients": names, "planner": args.settings}) + "\n")


INSTALL = r"""
systemctl stop gnosisvpn
for name in root worker ctl; do
  [ -f /usr/bin/gnosis_vpn-$name.packaged ] || cp -p /usr/bin/gnosis_vpn-$name /usr/bin/gnosis_vpn-$name.packaged
  install -m 755 /root/built/gnosis_vpn-$name /usr/bin/gnosis_vpn-$name
done
systemctl start gnosisvpn
sleep 3
sha256sum /usr/bin/gnosis_vpn-worker | cut -c1-16
"""

SET_VARIANT = r"""
printf '%s\n' "$1" > /etc/gnosisvpn/planner-variant
chmod 644 /etc/gnosisvpn/planner-variant
systemctl restart gnosisvpn
sleep 3
cat /etc/gnosisvpn/planner-variant
"""


def cmd_install(ctx: Ctx, args: argparse.Namespace) -> None:
    folder = Path(args.dir)
    binaries = {
        name: (folder / name).read_bytes() for name in ("gnosis_vpn-root", "gnosis_vpn-worker", "gnosis_vpn-ctl")
    }

    def put(name: str) -> str:
        host = ctx.hosts[name]
        run_script(host, "mkdir -p /root/built", [], timeout_s=30)
        for binary, data in binaries.items():
            write_file(host, f"/root/built/{binary}", data, mode="755", timeout_s=300)
        result = run_script(host, INSTALL, [], timeout_s=120)
        return result.stdout.strip() or result.stderr.strip()[:200]

    for name, text in each(put, ctx.names(args.clients)).items():
        log(f"{name}: worker sha256 {text}")


def cmd_variant(ctx: Ctx, args: argparse.Namespace) -> None:
    names = ctx.names(args.clients)

    def apply(name: str) -> str:
        result = run_script(ctx.hosts[name], SET_VARIANT, [args.name], timeout_s=60)
        return result.stdout.strip() or result.stderr.strip()[:200]

    for name, text in each(apply, names).items():
        log(f"{name}: variant {text}")
    for name, status in each(lambda n: reconnect(ctx, n), names).items():
        log(f"{name}: {status}")
    with (ctx.out / "floors.jsonl").open("a") as handle:
        handle.write(json.dumps({"at": time.time(), "clients": names, "variant": args.name}) + "\n")


def cmd_floor(ctx: Ctx, args: argparse.Namespace) -> None:
    names = ctx.names(args.clients)

    def apply(name: str) -> str:
        result = run_script(ctx.hosts[name], SET_FLOOR, [str(args.value)], timeout_s=60)
        return result.stdout.strip() or result.stderr.strip()[:200]

    for name, text in each(apply, names).items():
        log(f"{name}: {text}")
    for name, status in each(lambda n: reconnect(ctx, n), names).items():
        log(f"{name}: {status}")
    with (ctx.out / "floors.jsonl").open("a") as handle:
        handle.write(json.dumps({"at": time.time(), "clients": names, "floor": args.value}) + "\n")


def describe(data: dict) -> dict:
    start, end = data["start"], data["end"]
    seconds = [0.0] * max(1, int(end - start + 0.999))
    previous = 0
    for at, total in data["events"]:
        index = min(len(seconds) - 1, max(0, int(at - start)))
        seconds[index] += (total - previous) * 8 / 1e6
        previous = total
    busy = [v for v in seconds if v >= 0.5]
    rtts = [p["rtt_ms"] for p in data["pings"] if p.get("rtt_ms") is not None]
    return {
        "mb": data["bytes"] / 1e6,
        "avg": data["bytes"] * 8 / 1e6 / (end - start) if end > start else 0.0,
        "plateau": statistics.median(busy) if busy else None,
        "stalled": sum(1 for v in seconds if v < 0.5),
        "seconds": len(seconds),
        "first_byte": data["first_byte"] - start if data.get("first_byte") else None,
        "curl": data["curl_exit"],
        "rtt": statistics.median(rtts) if rtts else None,
        "lost": sum(1 for p in data["pings"] if p.get("rtt_ms") is None),
        "pings": len(data["pings"]),
    }


def fmt(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def one_pass(ctx: Ctx, label: str, number: int, names: list[str], deadline: float) -> None:
    stamp = time.strftime("%H%M%S", time.gmtime())
    start_at = time.time() + 8
    remote = f"{REMOTE_DIR}/classes-{label}-{number:02d}-{stamp}"

    def launch(name: str) -> str:
        host = ctx.hosts[name]
        config = {
            "start_at": start_at,
            "deadline_s": deadline,
            "bytes": ctx.run.config.ladder.transfer_bytes,
            "output": remote,
            "ping_target": ctx.ping_target,
            "url": f"http://{ctx.origin.ip}/payload.bin?label={label}&pass={number}&client={name}",
        }
        write_file(host, f"{remote}.json", json.dumps(config).encode())
        unit = f"por-{label}-{number:02d}-{stamp}"
        result = host.run(
            [
                "systemd-run",
                f"--unit={unit}",
                "/usr/bin/python3",
                f"{REMOTE_DIR}/ladder_agent.py",
                "download",
                f"{remote}.json",
            ],
            timeout_s=30,
        )
        return "" if result.ok else result.stderr.strip()[:200]

    for name, error in each(launch, names).items():
        if error:
            log(f"{name}: launch failed: {error}")
    time.sleep(max(0.0, start_at + deadline + 9 - time.time()))

    def fetch(name: str) -> dict | None:
        host = ctx.hosts[name]
        for _ in range(6):
            try:
                data = json.loads(read_file(host, f"{remote}/result.json", timeout_s=60))
                try:
                    data["pings"] = json.loads(read_file(host, f"{remote}/pings.json", timeout_s=60))
                except Exception:  # noqa: BLE001 - the result's own pings are kept
                    pass
                return data
            except Exception:  # noqa: BLE001 - not written yet
                time.sleep(4)
        return None

    folder = ctx.out / label
    folder.mkdir(exist_ok=True)
    for name, data in each(fetch, names).items():
        if data is None:
            log(f"{label} pass {number} {name}: no result")
            continue
        (folder / f"pass{number:02d}-{name}.json").write_text(json.dumps(data))
        s = describe(data)
        log(
            f"{label} pass {number} {name}: {s['mb']:6.1f} MB avg {s['avg']:5.2f} plateau {fmt(s['plateau'], '4.1f')}"
            f" stalled {s['stalled']}/{s['seconds']} s first byte {fmt(s['first_byte'], '4.1f')} s curl {s['curl']}"
            f" ping median {fmt(s['rtt'], '5.0f')} ms lost {s['lost']}/{s['pings']}"
        )
        with (ctx.out / "summary.tsv").open("a") as handle:
            row = [
                label,
                number,
                name,
                f"{start_at:.0f}",
                f"{s['mb']:.1f}",
                f"{s['avg']:.2f}",
                fmt(s["plateau"], ".1f"),
                s["stalled"],
                s["seconds"],
                fmt(s["first_byte"], ".1f"),
                s["curl"],
                fmt(s["rtt"], ".0f"),
                s["lost"],
                s["pings"],
            ]
            handle.write("\t".join(str(v) for v in row) + "\n")


def cmd_passes(ctx: Ctx, args: argparse.Namespace) -> None:
    names = ctx.names(args.clients)
    again = ctx.names(args.reconnect) if args.reconnect else []
    groups = [[name] for name in names] if args.solo else [names]
    for number in range(1, args.n + 1):
        if again:
            each(lambda n: reconnect(ctx, n), again)
        for group in groups:
            one_pass(ctx, args.label, number, group, args.deadline)
            time.sleep(args.gap)
    log(f"DONE {args.label}")


def cmd_collect(ctx: Ctx, _args: argparse.Namespace) -> None:
    def pull(name: str) -> str:
        host = ctx.hosts[name]
        folder = ctx.out / "recorders" / name
        folder.mkdir(parents=True, exist_ok=True)
        sizes = []
        for label, path in (
            ("rec", REC_DIR),
            ("worker-log", f"/home/{ctx.profile.worker.user}/.local/state/gnosisvpn"),
        ):
            with (folder / f"{label}.tar.gz").open("wb") as handle:
                proc = host.popen(["tar", "-C", path, "-czf", "-", "."])
                handle.write(proc.communicate()[0])
            sizes.append(f"{label} {(folder / f'{label}.tar.gz').stat().st_size // 1024} kB")
        return ", ".join(sizes)

    for name, text in each(pull, ctx.names("all")).items():
        log(f"{name}: {text}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("setup")
    p.add_argument("target")
    p.set_defaults(func=cmd_setup)
    p = sub.add_parser("connect")
    p.add_argument("target")
    p.add_argument("clients")
    p.set_defaults(func=cmd_connect)
    p = sub.add_parser("passes")
    p.add_argument("label")
    p.add_argument("n", type=int)
    p.add_argument("clients")
    p.add_argument("--deadline", type=float, default=90)
    p.add_argument("--reconnect", default="")
    p.add_argument("--gap", type=float, default=10)
    p.add_argument("--solo", action="store_true")
    p.set_defaults(func=cmd_passes)
    p = sub.add_parser("floor")
    p.add_argument("value", type=int)
    p.add_argument("clients")
    p.set_defaults(func=cmd_floor)
    p = sub.add_parser("planner")
    p.add_argument("settings")
    p.add_argument("clients")
    p.set_defaults(func=cmd_planner)
    p = sub.add_parser("install")
    p.add_argument("dir")
    p.add_argument("clients")
    p.set_defaults(func=cmd_install)
    p = sub.add_parser("variant")
    p.add_argument("name")
    p.add_argument("clients")
    p.set_defaults(func=cmd_variant)
    p = sub.add_parser("rec")
    p.set_defaults(func=cmd_rec)
    p = sub.add_parser("collect")
    p.set_defaults(func=cmd_collect)
    args = parser.parse_args()
    args.func(Ctx(args.run), args)


if __name__ == "__main__":
    sys.exit(main())
