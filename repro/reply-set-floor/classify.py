"""Per download: distinct relays in the reply set, and what kind of weights its candidates carry.

    classify.py RUN_DATA_DIR  (the bench run's data/classes folder)

unmeasured: weight equal to the value every candidate without a latency measurement gets (0.1667).
near_zero : weight below 0.01 (relayer on probation or edge measured dead).
"""

import collections, datetime, glob, gzip, os, re, statistics, sys

base = sys.argv[1]
UNMEASURED = 0.166707


def epoch(s):
    return datetime.datetime.strptime(s[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()


sets = collections.defaultdict(list)
for path in glob.glob(os.path.join(base, "paths", "*.log.gz")):
    client = os.path.basename(path).split(".")[0]
    for line in gzip.open(path, "rt", errors="replace"):
        if "rebuilt weighted path collection" not in line or "hops=1 " not in line:
            continue
        m = re.search(r"source=(0x\w{8}).*destination=(0x\w{8}).*candidates=\[(.*)\]", line)
        c = re.findall(r"path \[(0x\w{6})\w*, (0x\w{8})\w*\]\", ([0-9.e+-]+)", m.group(3))
        sets[client].append((epoch(line), m.group(1), [(r, float(w)) for r, _, w in c], c[0][1] if c else None))
# the return direction: the path's last hop is the client itself, the same in every return line; forward lines end at an exit
me = {}
for client, rows in sets.items():
    lasts = collections.Counter(last for _, src, _, last in rows)
    srcs = collections.Counter(src for _, src, _, _ in rows)
    me[client] = srcs.most_common(1)[0][0]  # forward sets start at the client: most common source
out = []
for line in open(os.path.join(base, "summary.tsv")):
    f = line.rstrip("\n").split("\t")
    label, number, client, start, mb, dur = f[0], int(f[1]), f[2], float(f[3]), float(f[4]), float(f[8])
    win = [s for s in sets.get(client, []) if start <= s[0] <= start + dur and s[1] != me[client]]
    # the exit the download ran through
    src = "0x60df4529" if label.startswith("G-") else "0x0d77f70b"  # packet keys of GVPN-GER-1 and GVPN-POR-1
    win = [s for s in win if s[1] == src]
    if len(win) < 5:
        continue
    relays = {r for s in win for r, _ in s[2]}
    unm = [sum(1 for _, w in s[2] if abs(w - UNMEASURED) < 2e-6) for s in win]
    nz = [sum(1 for _, w in s[2] if w < 0.01) for s in win]
    out.append(
        (
            label,
            number,
            client,
            mb,
            len(relays),
            statistics.mean(unm),
            sum(1 for u in unm if u) / len(win),
            statistics.mean(nz),
            len(win),
        )
    )
print(
    "label\tpass\tclient\tMB\trelays\tunmeasured_per_rebuild\tshare_rebuilds_with_unmeasured\tnear_zero_per_rebuild\trebuilds"
)
for o in out:
    print("\t".join(str(round(x, 2)) if isinstance(x, float) else str(x) for x in o))
print()
for name, pick in (("3 relays (fixed)", lambda o: o[4] == 3), ("4+ relays (rotating)", lambda o: o[4] > 3)):
    g = [o for o in out if pick(o)]
    if g:
        print(
            f"{name}: {len(g)} downloads; median MB {statistics.median(o[3] for o in g):.1f}; unmeasured candidates per rebuild: median {statistics.median(o[5] for o in g):.2f}, "
            f"range {min(o[5] for o in g):.2f} to {max(o[5] for o in g):.2f}; downloads with none at all: {sum(1 for o in g if o[5] == 0)}; "
            f"near-zero per rebuild: mean {statistics.mean(o[7] for o in g):.2f}"
        )
# relation between MB and unmeasured count / near-zero, rotating only
g = [o for o in out if o[4] > 3]
for lo, hi in ((0, 0.5), (0.5, 1.5), (1.5, 2.5), (2.5, 3.01)):
    b = [o for o in g if lo <= o[5] < hi]
    if b:
        print(
            f"rotating, unmeasured per rebuild {lo} to {hi}: {len(b)} downloads, median MB {statistics.median(o[3] for o in b):.1f}"
        )
