# 2026-11-28: why clients on one exit are served unevenly (GVPN-POR-1 and GVPN-GER-1, 5 clients)

**Question:** bench ladders on GVPN-POR-1 showed clients that were served very differently at the same
time: some at the 9.6 Mbit/s cap, some with ping around 1 s, some with ping around 3 s. Why?

**Measured:** 5 throwaway clients (DigitalOcean fra1, c-4) and one origin, bench run
`20261128-por-4clients-detail`, 08:13 to 09:45 UTC. Every download fetches a 200 MB file from the
origin through the tunnel and is stopped after 90 s, with one ping per second. 120 downloads in all.
Four ended earlier with an error (after 3, 21, 21 and 78 s), three of them with 0.0 MB. Direct downloads without the
VPN ran at 407 to 502 Mbit/s.

**Repository commit:** `948ac3e` plus the scripts added in the commit that adds this folder. The clients
were not lab machines: they were created, funded and deleted with
[gnosis_vpn-bench](https://github.com/SCBuergel/gnosis_vpn-bench), whose modules the scripts import.

**Short version for developers, with proposed actions:** [dev-summary.html](dev-summary.html).

**Follow-up with the root cause and one correction:** [../2026-11-28-reply-set-root-cause/](../2026-11-28-reply-set-root-cause/README.md).

| Phase | Clients and exit | Client version | Downloads |
| --- | --- | --- | --- |
| A-solo, A-norec | each client alone, GVPN-POR-1 | stable 1.2.0 | 13 |
| B-4x | clients 1 to 4 at once, GVPN-POR-1 | stable 1.2.0 | 32 |
| C-mixed | clients 1 to 4 at once, GVPN-POR-1 | 1, 2: stable 1.2.0; 3, 4: snapshot 1.2.1 (20261128011005) | 32 |
| E-reconnect | as C, every client reconnects before each pass | as C | 24 |
| G-solo, G-par | client 5 alone on GVPN-GER-1 (G-par at the same time as B) | stable 1.2.0 | 11 |
| G-snap | client 5 on GVPN-GER-1, at the same time as C | snapshot 1.2.1 | 8 |

Stable 1.2.0 is built on hoprnet `fa69827`, without the fix of hoprnet#8750 (PR #8760). The snapshot is
built on hoprnet `470809c`, which contains it and six later commits.

## Result

**What a client gets depends on the relays in its reply path set**, the three paths (exit, relay,
client) that the client hands to the exit for replies and rebuilds every 5 s.

| Reply path set during the download | Downloads | MB in 90 s: lowest / median / highest | Ping median |
| --- | --- | --- | --- |
| Fixed on three relays, GVPN-POR-1 | 14 | 81.9 / 103.2 / 106.8 | 124 to 376 ms |
| Fixed on three relays, GVPN-GER-1, after the reconnect, snapshot 1.2.1 | 7 | 102.0 / 105.4 / 107.3 | 93 to 170 ms |
| Fixed on three other relays, GVPN-GER-1, before the reconnect, stable 1.2.0 | 10 | 0.0 / 30.6 / 71.7 | 2.5 to 3.1 s in 8 of 10 |
| More than three relays (rotating; 4 to 9, 8 in 67 downloads), GVPN-POR-1 | 87 | 0.0 / 23.6 / 106.7 | 0.1 to 1.4 s |

Two downloads on GVPN-GER-1 (87.4 and 107.1 MB) had further relays in under 6% of the rebuilds and
are not in the table.

The table counts every download by its line in `relays.txt`. The summary block at the top of that file
leaves out two of the downloads that ended early, because they have fewer than 5 rebuilds in their
window (C-mixed pass 3 of client 2, G-solo pass 3), so it shows 86 and 16 where this table has 87 and 17.

- **A set fixed on three working relays runs at the cap** (about 105 MB in 90 s is 9.3 Mbit/s).
- **A set fixed on three other relays was poor for as long as it lasted**, with ping near 3 s. This is
  the "bad" class of the bench data. It ended at the reconnect of 09:14, which also changed that client
  from stable 1.2.0 to the snapshot. The new relays and the new version cannot be told apart here.
- **A rotating set stalls intermittently.** The client picks a different three of about eight relays at
  each rebuild. Among them are relays it judges dead again and again: `0x9c2a…` (announced as
  `test.ddns.hopr.online`), `0xa641…` and `0x0db3…`. This is the "middle" class.
- **The same relays work at times.** E-reconnect pass 6 of client 4 was fixed on `0xa641…`, `0x3ef3…`
  and `0x0db3…` and got 81.9 MB; it is in the first row of the table. The highest download of the
  rotating row, 106.7 MB, had two relays in every rebuild and a third slot that changed once.
- **The same client changes class when its set changes.** Client 1 had a fixed set and 100 to 106 MB in
  B passes 1 to 6. At 09:10:31 a channel closed, the third relay left the set, the third slot started
  to rotate, and the client fell to 71 and 79 MB and in phase C to 7 to 73 MB.
- **Concurrency is not needed.** Alone, clients got 0.4 to 68 MB (phase A), all with rotating sets. In
  phase B, clients 1 and 4 (fixed sets) and clients 2 and 3 (rotating sets) downloaded at the same time
  from the same exit: 102 and 104 MB against 16 and 10 MB (medians of 8 passes; the set of client 1 rotated in passes 7
  and 8).
- **The recorders are not the cause.** With them stopped (A-norec) three of four downloads were as poor.

## Stable against snapshot

| Phase | Stable 1.2.0 (clients 1, 2) | Snapshot 1.2.1 (clients 3, 4) |
| --- | --- | --- |
| C-mixed, 16 downloads each | median 20.8 MB, 4 at 60 MB or more | median 19.4 MB, 1 at 60 MB or more |
| E-reconnect, 12 downloads each | median 46.1 MB, 5 at 60 MB or more | median 72.8 MB, 9 at 60 MB or more |

**Not established either way.** All of these downloads but one had rotating sets. The snapshot logs
the probes of the fix (`probe out through a relayer on probation`), so the fix is active, but the
relays in question are intermittent, not dead: they deliver some replies, are revived
(`relayer revived by a reply`) and are drawn again.

On GVPN-GER-1 all 10 poor downloads were made with stable 1.2.0 and all 7 at the cap with the snapshot.
That is one client and one switch, and the relay set changed at the same reconnect, so it shows nothing
about the versions either.

## What the logs show

- **Stalls are lost replies.** In stalled 30 s windows the session discarded 30 to 90% of its frames
  (`session frames dropped in the last window`), and the client logged
  `component="paths" … reason="surbs_not_returning"`.
- **Relay verdicts flap.** Client 3 logged 68 dead verdicts in the 85 minutes of the run, 32 of them for
  `0x9c2a…`. The five clients together: 90 for `0x9c2a…`, 69 for `0xa641…`, 36 for `0x0db3…`.
- **Weights.** In a fixed set the three paths have distinct weights, mostly 0.10 to 0.20. In a rotating
  set most candidates have the same weight, 0.167. `candidate_count` is 3 in all but 11 of about 7,170
  rebuilds.
- **Near-zero weights (corrected):** 486 candidates of reply sets carry a weight below 0.0001,
  written in the log like `5.27e-6`: `0x9c2a…` (256), `0x0db3…` (110), `0x3ef3…` (104), `0x2999…` (12),
  `0xa641…` (4). An earlier version of this page reported them as weights of 1.06 to 9.63 and called
  them unexplained; the script had dropped the exponent. 105 of them come within 5 minutes after the
  client judged that relay dead and 255 later than that; 126 are for a relay the client had not judged
  dead before. The planner has two floors that give such weights (an edge that probes measured dead,
  a relay on probation); these candidates still hold one of the three slots. Counting every weight
  below 0.01, 1,761 of the 7,173 reply-set rebuilds had at least one such candidate. See
  `../2026-11-28-reply-set-root-cause/`, which also explains why a set is fixed or rotating.

## Not shown

- **Why a set is fixed or rotating.** After a reconnect 23 of 24 sets were rotating in the first 90 s.
  Clients 1 and 4 had fixed sets about 30 minutes after connecting; clients 2 and 3, connected 7 minutes
  earlier, did not.
- **Which relay of the poor fixed set on GVPN-GER-1 was at fault** (`0xb995…`, `0x0442…`, `0x3bf6…`;
  `0x0442…` was also in the good set), **and whether the other relays or the snapshot ended it.** The
  client judged none of the three dead while the set was poor.
- **Whether the relays lose the replies or the exit never sends them.** Nothing was read on the exits
  or the relays.
- **Other days.** On 27 Nov the bench saw 4 to 6 clients served evenly on the same exit.
- One run; the phases ran one after the other, so time and phase are confounded.

## Changes

- Each client's Safe was topped up with 80 wxHOPR at 09:16 UTC (400 in all), because two Safes were
  empty and the payment pools were near their refill threshold. No payment error was logged in the run.
- Clients 1 and 3 logged at `debug`, the others at `info,hopr_transport::path::planner=debug`.

## Files

| File | Content |
| --- | --- |
| `summary.tsv` | One line per download: phase, pass, client, start (epoch), MB, average Mbit/s, median Mbit/s of the seconds with data, seconds without data, seconds, first byte (s), curl exit (-15: stopped at the 90 s deadline; 18, 28, 56: ended earlier with an error), ping median (ms), pings lost, pings sent |
| `dev-summary.html` | One page for developers: the result and seven proposed actions |
| `relays.txt` | Per download: share of rebuilds in which each relay was in the reply set, dead verdicts in the window |
| `../../repro/por-classes/` | `drive.py` (phases), `rec.sh` (per-second recorders), `relays.py` (the table above), `pull-paths.py`, `sh.py`, `topup.py` |

Raw data (downloads with per-second ping, recorder output, worker logs; contains addresses) is in the
bench run directory under `data/classes/`, not in git.
