"""Per relay: how a download's MB relates to that relay's share of the reply-set weight during it.

relay_effect.py RUN_DATA_DIR [LABEL_PREFIXES]   (GVPN-POR-1 downloads only)
"""

import collections, datetime, glob, gzip, os, re, statistics, sys

base = sys.argv[1]
prefixes = tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else ("",)
EXIT = "0x0d77f70b"


def epoch(s):
    return datetime.datetime.strptime(s[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()


sets = collections.defaultdict(list)
dead = collections.defaultdict(list)
for path in glob.glob(os.path.join(base, "paths", "*.log.gz")):
    client = os.path.basename(path).split(".")[0]
    for line in gzip.open(path, "rt", errors="replace"):
        if "rebuilt weighted path collection" in line and "hops=1 " in line:
            m = re.search(r"source=(0x\w{8}).*candidates=\[(.*)\]", line)
            if m.group(1) != EXIT:
                continue
            c = [(r, float(w)) for r, w in re.findall(r"path \[(0x\w{4})\w*, 0x\w+\]\", ([0-9.e+-]+)", m.group(2))]
            sets[client].append((epoch(line), c))
rows = []
for line in open(os.path.join(base, "summary.tsv")):
    f = line.rstrip("\n").split("\t")
    label, client, start, mb, dur = f[0], f[2], float(f[3]), float(f[4]), float(f[8])
    if label.startswith("G-") or not label.startswith(prefixes) or dur < 60:
        continue
    win = [c for t, c in sets.get(client, []) if start <= t <= start + dur]
    if len(win) < 5:
        continue
    share = collections.Counter()
    for c in win:
        tot = sum(w for _, w in c) or 1
        for r, w in c:
            share[r] += w / tot / len(win)
    rows.append((mb, share))
relays = sorted({r for _, s in rows for r in s})
print(f"{len(rows)} downloads")
print("relay\tmean_share\tn_high\tmedian_MB_high\tn_low\tmedian_MB_low\tspearman")


def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2
        i = j + 1
    return r


for r in relays:
    x = [s.get(r, 0.0) for _, s in rows]
    y = [mb for mb, _ in rows]
    hi = [mb for (mb, s) in rows if s.get(r, 0) >= 0.2]
    lo = [mb for (mb, s) in rows if s.get(r, 0) < 0.05]
    rx, ry = rank(x), rank(y)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    rho = sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / den if den else float("nan")
    print(
        f"{r}\t{statistics.mean(x):.3f}\t{len(hi)}\t{statistics.median(hi) if hi else float('nan'):.1f}\t{len(lo)}\t{statistics.median(lo) if lo else float('nan'):.1f}\t{rho:+.2f}"
    )
