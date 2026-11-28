"""Per download: distinct relays in the reply set, and what kind of weights its candidates carry.

    classify.py RUN_DATA_DIR [--keep LABEL:CLIENT,...] [--connected-only]

RUN_DATA_DIR is a bench run's data/classes folder with summary.tsv and paths/<client>.log.gz
(the worker log lines "rebuilt weighted path collection"; see make-paths.sh). The table goes to
stdout, a summary by group to stderr.

--keep            only these downloads, e.g. P1:client1,P1:client2 (the ones on shipped settings)
--connected-only  leave out downloads that ended with curl 28 in under 30 s (client not connected)

unmeasured: weight equal to the value a candidate without a latency measurement gets (0.1667).
near_zero : weight below 0.01 (relay on probation, or an edge that probes measured dead).
A download with fewer than 5 reply-set rebuilds in its window is not listed.
"""

import collections
import datetime
import glob
import gzip
import os
import re
import statistics
import sys

args = sys.argv[1:]
base = args.pop(0)
keep = None
connected_only = False
while args:
    flag = args.pop(0)
    if flag == "--keep":
        keep = {tuple(item.split(":")) for item in args.pop(0).split(",")}
    elif flag == "--connected-only":
        connected_only = True
    else:
        sys.exit(f"unknown argument {flag}")
UNMEASURED = 0.166707
# Packet keys of the exits, as the log prints them: GVPN-GER-1 for labels G-*, else GVPN-POR-1.
EXIT_GER, EXIT_POR = "0x60df4529", "0x0d77f70b"


def epoch(stamp):
    return datetime.datetime.strptime(stamp[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()


sets = collections.defaultdict(list)
for path in glob.glob(os.path.join(base, "paths", "*.log.gz")):
    client = os.path.basename(path).split(".")[0]
    with gzip.open(path, "rt", errors="replace") as handle:
        for line in handle:
            if "rebuilt weighted path collection" not in line or "hops=1 " not in line:
                continue
            m = re.search(r"source=(0x\w{8}).*candidates=\[(.*)\]", line)
            found = re.findall(r"path \[(0x\w{6})\w*, 0x\w+\]\", ([0-9.e+-]+)", m.group(2))
            sets[client].append((epoch(line), m.group(1), [(relay, float(weight)) for relay, weight in found]))

out = []
with open(os.path.join(base, "summary.tsv")) as handle:
    for line in handle:
        f = line.rstrip("\n").split("\t")
        label, number, client, start, mb, dur, curl = (
            f[0],
            int(f[1]),
            f[2],
            float(f[3]),
            float(f[4]),
            float(f[8]),
            f[10],
        )
        if keep is not None and (label, client) not in keep:
            continue
        if connected_only and curl == "28" and dur < 30:
            continue
        source = EXIT_GER if label.startswith("G-") else EXIT_POR
        win = [s for s in sets.get(client, []) if start <= s[0] <= start + dur and s[1] == source]
        if len(win) < 5:
            continue
        relays = {relay for s in win for relay, _ in s[2]}
        unmeasured = [sum(1 for _, w in s[2] if abs(w - UNMEASURED) < 2e-6) for s in win]
        near_zero = [sum(1 for _, w in s[2] if w < 0.01) for s in win]
        out.append(
            (label, number, client, mb, len(relays), statistics.mean(unmeasured),
             sum(1 for u in unmeasured if u) / len(win), statistics.mean(near_zero), len(win))
        )  # fmt: skip

print(
    "label\tpass\tclient\tMB\trelays\tunmeasured_per_rebuild\tshare_rebuilds_with_unmeasured\tnear_zero_per_rebuild\trebuilds"
)
for row in out:
    print("\t".join(str(round(x, 2)) if isinstance(x, float) else str(x) for x in row))


def say(text):
    print(text, file=sys.stderr)


for name, pick in (("3 relays (fixed)", lambda o: o[4] == 3), ("4+ relays (rotating)", lambda o: o[4] > 3)):
    group = [o for o in out if pick(o)]
    if group:
        say(
            f"{name}: {len(group)} downloads; median MB {statistics.median(o[3] for o in group):.1f}; "
            f"with no unmeasured candidate at all: {sum(1 for o in group if o[5] == 0)}"
        )
rotating = [o for o in out if o[4] > 3]
for column, title, bins in (
    (5, "unmeasured per rebuild", ((0, 0.5), (0.5, 1.5), (1.5, 3.01))),
    (7, "near-zero per rebuild", ((0, 0.05), (0.05, 0.5), (0.5, 3.01))),
):
    for low, high in bins:
        chosen = [o[3] for o in rotating if low <= o[column] < high]
        if chosen:
            say(
                f"rotating, {title} {low} to {high}: {len(chosen)} downloads, median MB {statistics.median(chosen):.1f}"
            )
