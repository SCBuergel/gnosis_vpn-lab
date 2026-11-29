"""Per download of the cut-variant test: variant, volume and what the reply path set looked like.

    analyze.py RUN_DATA_DIR LOG_DIR [--relay PREFIX] [--sets FILE] > downloads.tsv

RUN_DATA_DIR  a bench run's data/classes folder: summary.tsv (one line per download) and
              floors.jsonl (when which clients were switched to which cut variant).
LOG_DIR       the worker logs, one folder per client: LOG_DIR/clientN/worker.log*
--relay       address prefix of the relay to report on (default 0x9c2a)
--sets        also write every reply-set rebuild to FILE (JSON), the input of after_relay.py

The table goes to stdout, the summaries to stderr. A download made while the client was not
connected (curl 28 in under 30 s) is left out. A download with fewer than 5 reply-set rebuilds
in its 90 s has no reply-set figures and is left out of the summaries by relay.

The patched build logs the candidates of a cut by packet key and the planner logs the chosen
paths by chain address. The two are matched here: the address of a chosen path must be one of
the candidates of the cut logged just before it, and over all rebuilds only one key is left.
"""

import collections
import datetime
import glob
import json
import os
import re
import statistics
import sys

# Packet key of GVPN-POR-1, the source of every reply path, as the log prints it.
EXIT = "0x0d77f70b"
# The value of a candidate with nothing held against it; measured ones can be higher.
BASE_VALUE = 0.25

args = sys.argv[1:]
relay = "0x9c2a"
if "--relay" in args:
    at = args.index("--relay")
    relay = args[at + 1]
    del args[at : at + 2]
sets_file = None
if "--sets" in args:
    at = args.index("--sets")
    sets_file = args[at + 1]
    del args[at : at + 2]
if len(args) != 2:
    sys.exit(__doc__)
run_dir, log_dir = args


def stamp(line: str) -> float:
    return datetime.datetime.fromisoformat(line[:26] + "+00:00").timestamp()


# First pass: reply-set rebuilds and the candidate list of the cut before each of them.
sets = collections.defaultdict(list)  # client -> (time, addresses)
candidates = collections.defaultdict(list)  # client -> (time, [(key, value)])
possible: dict[str, set[str]] = {}  # address -> packet keys it can still be
for path in sorted(glob.glob(os.path.join(log_dir, "client*", "worker.log*"))):
    client = os.path.basename(os.path.dirname(path))
    cut = None
    with open(path, errors="replace") as handle:
        for line in handle:
            if "candidates before the cut" in line:
                if 'direction="return"' in line and f"src={EXIT}" in line and "hops=1" in line:
                    found = re.findall(r'\("(0x[0-9a-f]{64})", ([0-9.e-]+), (None|Some)', line)
                    cut = (line[:19], {key for key, _, _ in found})
                    candidates[client].append(
                        (stamp(line), [(key, float(value), latency == "Some") for key, value, latency in found])
                    )
            elif "rebuilt weighted path collection" in line and f"source={EXIT}" in line and "hops=1" in line:
                chosen = set(re.findall(r"validated path \[(0x[0-9a-f]{40}),", line))
                sets[client].append((stamp(line), frozenset(address[:6] for address in chosen)))
                if cut and cut[0] == line[:19]:
                    for address in chosen:
                        possible[address] = possible.get(address, set(cut[1])) & cut[1]
                cut = None
changed = True
while changed:
    changed = False
    for address, keys in possible.items():
        if len(keys) == 1:
            key = next(iter(keys))
            for other, other_keys in possible.items():
                if other != address and key in other_keys:
                    other_keys.discard(key)
                    changed = True
unresolved = [address[:6] for address, keys in possible.items() if len(keys) != 1]
if unresolved:
    print(f"packet key not resolved for {unresolved}", file=sys.stderr)
address_of = {next(iter(keys)): address[:6] for address, keys in possible.items() if len(keys) == 1}

if sets_file:
    with open(sets_file, "w") as handle:
        json.dump(
            {client: [(when, sorted(members)) for when, members in found] for client, found in sets.items()}, handle
        )

switches = [json.loads(line) for line in open(os.path.join(run_dir, "floors.jsonl"))]


def variant(client: str, when: float) -> str:
    name = "packaged"
    for switch in switches:
        if switch["at"] <= when and client in switch["clients"] and "variant" in switch:
            name = switch["variant"]
    return name


rows = []
print("label\tpass\tclient\tvariant\tmb\trebuilds\trelays\tset_changes\tshare_relay\tcurl_exit")
for line in open(os.path.join(run_dir, "summary.tsv")):
    part = line.rstrip("\n").split("\t")
    label, number, client, start, megabytes = part[0], int(part[1]), part[2], float(part[3]), float(part[4])
    seconds, curl_exit = float(part[8]), part[10]
    if label == "BASE":
        kind = "packaged"
    else:
        kind = variant(client, start)
    if curl_exit == "28" and seconds < 30:
        continue
    window = [members for when, members in sets[client] if start <= when <= start + 90]
    if len(window) >= 5:
        relays = len(frozenset().union(*window))
        changes = sum(1 for before, after in zip(window, window[1:]) if before != after)
        share = sum(relay in members for members in window) / len(window)
        figures = f"{relays}\t{changes}\t{share:.3f}"
    else:
        relays = changes = share = None
        figures = "-\t-\t-"
    rows.append((label, number, client, kind, megabytes, relays, changes, share))
    print(f"{label}\t{number}\t{client}\t{kind}\t{megabytes:.1f}\t{len(window)}\t{figures}\t{curl_exit}")


def show(name: str, chosen: list) -> None:
    volumes = [row[4] for row in chosen]
    if not volumes:
        print(f"{name:46s} n=  0", file=sys.stderr)
        return
    under = sum(volume < 60 for volume in volumes)
    print(
        f"{name:46s} n={len(volumes):3d} lowest {min(volumes):5.1f} median {statistics.median(volumes):5.1f} "
        f"highest {max(volumes):5.1f} under 60 MB {under:3d}",
        file=sys.stderr,
    )


def figures(name: str, chosen: list) -> None:
    measured = [row for row in chosen if row[5] is not None]
    if measured:
        print(
            f"{name:46s} relays per download, median {statistics.median(row[5] for row in measured)}; "
            f"set changes, median {statistics.median(row[6] for row in measured)}; "
            f"{relay} in the set in {sum(row[7] > 0 for row in measured)} of {len(measured)}",
            file=sys.stderr,
        )


groups = collections.OrderedDict()
for row in rows:
    groups.setdefault(row[0].rstrip("0123456789") or row[0], []).append(row)
for group, members in groups.items():
    for kind in ("packaged", "stock", "rank", "sticky"):
        chosen = [row for row in members if row[3] == kind]
        if chosen:
            show(f"{group} {kind}", chosen)
            figures(f"{group} {kind}", chosen)
tested = [row for row in rows if row[3] != "packaged"]
print("", file=sys.stderr)
for kind in ("stock", "rank", "sticky"):
    show(f"all rounds, {kind}", [row for row in tested if row[3] == kind])
    figures(f"all rounds, {kind}", [row for row in tested if row[3] == kind])
measured = [row for row in tested if row[7] is not None]
print(f"\ndownloads with reply-set figures: {len(measured)}", file=sys.stderr)
show(f"{relay} never in the set", [row for row in measured if row[7] == 0])
show(f"{relay} in under 10% of rebuilds", [row for row in measured if 0 < row[7] < 0.1])
show(f"{relay} in 10% or more", [row for row in measured if row[7] >= 0.1])
show(f"no {relay}, 3 relays", [row for row in measured if row[7] == 0 and row[5] == 3])
show(f"no {relay}, more than 3 relays", [row for row in measured if row[7] == 0 and row[5] > 3])
show(f"no {relay}, 10 or more set changes", [row for row in measured if row[7] == 0 and row[6] >= 10])
for kind in ("stock", "rank", "sticky"):
    show(f"{kind} without {relay}", [row for row in measured if row[3] == kind and row[7] == 0])
    show(f"{kind} with {relay}", [row for row in measured if row[3] == kind and row[7] > 0])

# How the planner values each return candidate, and how many of a list have a latency.
since = min((switch["at"] for switch in switches if "variant" in switch), default=0)
seen = collections.Counter()
full = collections.Counter()
lists = 0
with_latency = collections.Counter()
for client, entries in candidates.items():
    for when, found in entries:
        if when < since:
            continue
        lists += 1
        with_latency[min(3, sum(latency for _, _, latency in found))] += 1
        for key, value, _ in found:
            name = address_of.get(key, key[:6] + "(key)")
            seen[name] += 1
            full[name] += value >= BASE_VALUE - 1e-9
print(f"\ncandidate lists of the cut: {lists}", file=sys.stderr)
for name, count in seen.most_common():
    print(
        f"{name:14s} a candidate in {100 * count / lists:3.0f}% of the lists, at a value of 0.25 or more in "
        f"{100 * full[name] / count:3.0f}% of those",
        file=sys.stderr,
    )
print(
    f"candidates with a latency per list: none {100 * with_latency[0] / lists:.0f}%, one or two "
    f"{100 * (with_latency[1] + with_latency[2]) / lists:.0f}%, three or more {100 * with_latency[3] / lists:.0f}%",
    file=sys.stderr,
)
# Passes with five or six connected clients in which all but one at most got under 80 MB.
passes = collections.defaultdict(list)
for row in tested:
    passes[(row[0], row[1])].append(row)
shared = sorted(
    key
    for key, members in passes.items()
    if len(members) >= 5 and sum(row[4] < 80 for row in members) >= len(members) - 1
)
print(
    f"\npasses with 5 or 6 connected clients, all but one at most under 80 MB: {len(shared)} of {len(passes)}: {shared}",
    file=sys.stderr,
)
for kind in ("stock", "rank", "sticky"):
    show(f"{kind} in those passes", [row for row in tested if row[3] == kind and (row[0], row[1]) in shared])
    show(f"{kind} in the other passes", [row for row in tested if row[3] == kind and (row[0], row[1]) not in shared])
