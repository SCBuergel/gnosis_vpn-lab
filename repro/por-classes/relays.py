"""Relate each download to the relays in the client's reply path set while it ran.

relays.py RUN_DIR  -> per relay: downloads with the relay in the reply set (share of rebuilds
>= 20%) and without, and the median MB of each group; then one line per download.
"""
import collections, datetime, glob, gzip, json, os, re, statistics, sys

run = sys.argv[1]
base = os.path.join(run, "data", "classes")
EXITS = {"0x71333eca", "0xe5ce4ae0", "0x4e976116"}
# packet keys of the exits, as the planner logs them as the source of a reply path set
EXIT_KEY = {"P": "0x0d77f70b", "G": "0x60df4529"}

def epoch(stamp):
    return datetime.datetime.strptime(stamp[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()

sets = {}      # client -> [(t, [relay, ...], total_weight)]
dead = {}      # client -> [(t, key)]
for path in glob.glob(os.path.join(base, "paths", "*.log.gz")):
    client = os.path.basename(path).split(".")[0]
    sets[client], dead[client] = [], []
    for line in gzip.open(path, "rt", errors="replace"):
        if "rebuilt weighted path collection" in line:
            m = re.search(r"source=(0x\w{8}).*total_weight=([\d.]+).*candidates=\[(.*)\]", line)
            c = re.findall(r"path \[(0x\w+), (0x\w+)\]\", ([\d.]+)", m.group(3)) if m else []
            if c and c[0][1][:10] not in EXITS:
                sets[client].append((epoch(line), [a[:6] for a, _, _ in c], m.group(1)))
        elif "relayer judged dead" in line:
            dead[client].append(epoch(line))

rows = []
for line in open(os.path.join(base, "summary.tsv")):
    f = line.rstrip("\n").split("\t")
    label, number, client, start, mb = f[0], int(f[1]), f[2], float(f[3]), float(f[4])
    dur = float(f[8])
    key = EXIT_KEY["G" if label.startswith("G-") else "P"]
    window = [s for s in sets.get(client, []) if start <= s[0] <= start + dur and s[2] == key]
    count = collections.Counter(r for _, relays, _ in window for r in relays)
    share = {r: k / len(window) for r, k in count.items()} if window else {}
    verdicts = sum(1 for t in dead.get(client, []) if start <= t <= start + dur)
    rows.append((label, number, client, mb, share, len(window), verdicts, f[11]))

relays = sorted({r for row in rows for r in row[4]})
usable = [row for row in rows if row[5] >= 5 and not row[0].startswith("G-")]
print(f"Portugal downloads with path data: {len(usable)}")
print("reply set   downloads  MB min / median / max")
for name, test in (("fixed (3 relays)", lambda r: len(r[4]) == 3), ("rotating", lambda r: len(r[4]) > 3)):
    for where, rows_ in (("Portugal", usable), ("Germany", [r for r in rows if r[5] >= 5 and r[0].startswith("G-")])):
        v = sorted(r[3] for r in rows_ if test(r))
        if v:
            print(f"{name:17s} {where:9s} {len(v):3d}  {v[0]:6.1f} / {statistics.median(v):6.1f} / {v[-1]:6.1f}")
print("relay   in set: n, median MB | not in set: n, median MB")
for r in relays:
    a = [row[3] for row in usable if row[4].get(r, 0) >= 0.2]
    b = [row[3] for row in usable if row[4].get(r, 0) < 0.2]
    if a and b:
        print(f"{r}  {len(a):3d} {statistics.median(a):6.1f} | {len(b):3d} {statistics.median(b):6.1f}")
print()
for label, number, client, mb, share, n, verdicts, rtt in rows:
    text = " ".join(f"{r}:{int(100 * v)}" for r, v in sorted(share.items(), key=lambda x: -x[1]))
    print(f"{label:8s} {number:2d} {client} {mb:6.1f} MB ping {rtt:>5s} dead-verdicts {verdicts} distinct {len(share)} | {text}")
