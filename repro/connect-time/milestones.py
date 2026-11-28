#!/usr/bin/env python3
"""Connection milestones of repeated connects, from the driver's events.log and the client's worker log.

    milestones.py EVENTS_LOG CLIENT_LOG OUT_DIR

Writes OUT_DIR/milestones.tsv (run, seconds after the connect command, event, detail) and
OUT_DIR/steps.tsv (one line per step, one column per run, seconds). Times count from the
moment connect5.sh issued `gnosis_vpn-ctl connect`. An empty cell: the event was not logged
before the client reported the connection as established.
"""

import datetime as dt
import re
import sys

PATTERNS = [
    ("session_request", r"new session request.*pseudonym=(\w+)"),
    ("session_request_repeated", r"repeating it challenge=\d+ resend=(\d)"),
    ("session_ready", r"session is ready session_id=(\w+) surb_level=(\d+)"),
    ("probe_ready", r"probe: probe ready"),
    ("establishing", r"establishing connection to new"),
    ("session_ended", r"client session ended session_id=(\w+)"),
    ("sidecar_open", r"relayer side-car open"),
    ("deposit_buffered", r"deposit buffered"),
    ("commitment_parts_resent", r"re-sent the requested SSA commitment parts.*num_messages=(\d+)"),
    ("proof_done", r"Curvy proof timing.*total_ms=(\d+)"),
    ("deposit_relayed", r"aggregated Curvy PIX allocations.*relayed=true"),
    ("relayer_unreachable", r"the Curvy relayer is unreachable"),
    ("tunnel_ping_timeout", r"ping through the tunnel failed.*failures=(\d+)"),
    ("first_data_from_exit", r"inbound stall ended on its own run=([\d.]+)s"),
    ("holding_user_traffic", r"holding user traffic until"),
    ("connected", r"connection established successfully"),
]


def ts(text):
    return dt.datetime.strptime(text[:26].rstrip("Z"), "%Y-%m-%dT%H:%M:%S.%f")


def main(events_path, log_path, out_dir):
    events = [line.split(" ", 1) for line in open(events_path)]
    starts = [(ts(t), int(m.group(1))) for t, rest in events if (m := re.match(r"run (\d) connect-issued", rest))]
    ends = [ts(t) for t, rest in events if re.match(r"run \d disconnect$", rest.strip())]
    lines = [line for line in open(log_path) if line[:4] == "2026"]
    rows, steps = [], {}
    for (t0, run), t1 in zip(starts, ends, strict=True):
        seen = []
        for line in lines:
            t = ts(line)
            if t < t0 or t > t1:
                continue
            for name, pattern in PATTERNS:
                m = re.search(pattern, line)
                if m:
                    sec = (t - t0).total_seconds()
                    seen.append((sec, name, m.groups()))
                    rows.append(f"{run}\t{sec:.2f}\t{name}\t{' '.join(m.groups())}")
                    break
        t_conn = next(s for s, n, _ in seen if n == "connected")

        def at(name, nth=0, before=t_conn):
            hits = [s for s, n, _ in seen if n == name and s <= before]
            return hits[nth] if len(hits) > nth else None

        ready = [s for s, n, _ in seen if n == "session_ready"]  # probe, registration, side-car, data
        proof_ms = next(int(g[0]) for _, n, g in seen if n == "proof_done")
        proof_start = at("proof_done") - proof_ms / 1000
        relayed, first = at("deposit_relayed"), at("first_data_from_exit")
        steps[run] = [
            ("probe session opens", ready[0]),
            ("exit check until probe ready", at("probe_ready") - ready[0]),
            ("registration session opens", ready[1] - at("establishing")),
            ("WireGuard key registered", at("session_ended") - ready[1]),
            ("side-car session ready", ready[2] - at("session_ended")),
            ("data session opens", ready[3] - ready[2]),
            ("TUNNEL UP AFTER", ready[3]),
            ("wait before the proof starts", proof_start - ready[3]),
            ("payment proof", proof_ms / 1000),
            ("proof done until relayer answers", relayed - at("proof_done") if relayed else None),
            ("DEPOSIT RELAYED AFTER", relayed),
            ("relayer answer until first data from exit", first - relayed if relayed else None),
            ("FIRST DATA FROM EXIT AFTER", first),
            ("first data until connected", t_conn - first),
            ("CONNECTED AFTER", t_conn),
            ("first tunnel ping timeout after", at("tunnel_ping_timeout")),
            ("holding user traffic logged after", at("holding_user_traffic")),
        ]
    with open(f"{out_dir}/milestones.tsv", "w") as f:
        f.write("run\tseconds\tevent\tdetail\n" + "\n".join(rows) + "\n")
    runs = sorted(steps)
    with open(f"{out_dir}/steps.tsv", "w") as f:
        f.write("step\t" + "\t".join(f"run{r}" for r in runs) + "\n")
        for i, (name, _) in enumerate(steps[runs[0]]):
            cells = ["" if steps[r][i][1] is None else f"{steps[r][i][1]:.1f}" for r in runs]
            f.write(name + "\t" + "\t".join(cells) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
