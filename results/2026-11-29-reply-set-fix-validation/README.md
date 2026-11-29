# 2026-11-29: a changed cut of the reply path set, tested on six clients (hoprnet#8778)

**Question:** does choosing the members of the reply path set by the planner's own value, as
suggested in [../2026-11-28-reply-set-root-cause/](../2026-11-28-reply-set-root-cause/README.md),
improve what clients get on GVPN-POR-1?

**Measured:** 6 throwaway clients (DigitalOcean fra1, c-4) and one origin, bench run
`20261129-000443-portugal-piz-palu-prod-v1_2-snap1128-piz-palu-prod`, production network, exit
GVPN-POR-1, 00:15 to 04:04 UTC. Every download fetches a 200 MB file from the origin through the
tunnel and is stopped after 90 s; all six clients download at the same time. 342 downloads: 30 on
the packaged snapshot `1.2.0+20261128011005` (client 1.2.1), 312 on a build of the same sources
with the patch below. 22 are left out because the client was not connected (20 in S1 and S2, where
the exit refused registrations after the restarts, `http_404_register`; one each in T1 and U1).

**The build:** gnosis_vpn-client `e816fe1` with hoprnet `470809c` (what the snapshot pins), plus
[`cut-variants.diff`](../../repro/reply-set-fix/cut-variants.diff) on
`transport/hopr/src/path/selector.rs`. The worker reads one word from
`/etc/gnosisvpn/planner-variant` at start, so one binary runs all three variants:

| Variant | Cut of the return candidates to `min_paths_anonymity_floor` (3) |
| --- | --- |
| `stock` | unchanged code: lowest measured latency first, free slots filled in the shuffled order of the graph traversal |
| `rank` | highest value first (the cost the planner already computes for each candidate), one path per first relay; ties keep the shuffled order |
| `sticky` | as `rank`, but a member of the previous cut keeps its slot while its value is at least 1% of the best |

Worker binary sha256 `b4dc31ad…`. The build also logs the candidates of every cut.

**Repository commit:** `d6b756f` plus the scripts added in the commit that adds this folder.

## Result

**Both changed cuts give most downloads the cap; the stock cut does not.** MB in 90 s; about 105 MB
is the cap.

| Rounds | Variant | Downloads | MB: lowest / median / highest | Under 60 MB |
| --- | --- | --- | --- | --- |
| BASE, 00:15 to 00:25 | packaged snapshot | 30 | 0.0 / 20.9 / 91.1 | 24 |
| S1, S2, 00:29 to 01:02 | stock | 38 | 0.0 / 70.0 / 98.3 | 18 |
| | sticky | 38 | 59.8 / 96.0 / 106.9 | 1 |
| T1 to T3, 01:21 to 02:31 | stock | 36 | 0.0 / 44.5 / 102.4 | 21 |
| | rank | 36 | 0.1 / 92.1 / 104.2 | 5 |
| | sticky | 35 | 12.6 / 95.9 / 106.4 | 5 |
| U1 to U3, 02:53 to 04:04 | stock | 36 | 0.0 / 26.6 / 106.2 | 21 |
| | rank | 36 | 0.0 / 86.2 / 105.2 | 6 |
| | sticky | 35 | 0.4 / 92.2 / 107.0 | 3 |
| All rounds on the build | stock | 110 | 0.0 / 44.5 / 106.2 | 60 |
| | rank | 72 | 0.0 / 90.6 / 105.2 | 11 |
| | sticky | 108 | 0.4 / 95.2 / 107.0 | 9 |

Median per client and round (downloads counted in brackets where not 8 in S and 6 in T and U):

| Client | S1 | S2 | T1 | T2 | T3 | U1 | U2 | U3 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | sticky 92.6 (6) | stock 92.8 (6) | rank 96.8 | sticky 91.5 | stock 11.5 | stock 9.5 | rank 87.5 | sticky 99.8 |
| 2 | sticky 93.0 (6) | stock 20.4 | rank 92.0 | sticky 99.5 | stock 38.2 | stock 14.1 | rank 92.3 | sticky 100.0 |
| 3 | sticky 100.3 | stock 15.1 (6) | sticky 97.4 | stock 46.1 | rank 88.4 | sticky 91.8 | stock 23.1 | rank 80.8 |
| 4 | stock 15.3 (6) | sticky 98.0 (6) | sticky 101.7 (5) | stock 10.9 | rank 91.7 | sticky 81.5 (5) | stock 23.9 | rank 86.0 |
| 5 | stock 91.0 (6) | sticky 95.7 (6) | stock 100.4 | rank 98.2 | sticky 82.7 | rank 75.4 | sticky 95.0 | stock 98.6 |
| 6 | stock 83.6 (6) | sticky 97.2 (6) | stock 89.8 | rank 90.5 | sticky 93.8 | rank 83.5 | sticky 86.7 | stock 90.0 |

- **Every client was good on both changed cuts, in every round** (medians 75.4 to 101.7 MB). On the
  stock cut the median was under 50 MB in 11 of 18 client-rounds.
- **Ranking by value is what helps; keeping members adds little.** `rank` still rotates (5 relays
  and 16 set changes per download, medians) and reaches a median of 90.6 MB; `sticky` holds its set
  (3 relays, 0 changes) and reaches 95.2 MB.
- **Rotation is not the harm, one relay is.** Of the 290 downloads on the build with enough rebuilds
  to classify:

| Relay `0x9c2a…` (announced as `test.ddns.hopr.online`) | Downloads | MB: lowest / median / highest | Under 60 MB |
| --- | --- | --- | --- |
| Never in the reply set | 210 | 0.0 / 93.3 / 107.0 | 22 |
| In under 10% of the rebuilds | 36 | 0.0 / 18.2 / 97.4 | 25 |
| In 10% or more | 44 | 0.0 / 23.2 / 95.4 | 33 |

  Stock downloads without it: median 93.2 MB (36 downloads, 3 under 60 MB). Downloads without it
  whose set changed 10 times or more: median 90.7 MB (72).
- **The stock cut lets this relay in, the changed cuts keep it out.** It was in the set in 74 of 110
  stock downloads, 3 of 72 with `rank`, 3 of 108 with `sticky`.
- **The planner already rates it low.** `0x9c2a…` had a value of 0.25 or more (0.25 is what a
  candidate with nothing held against it gets) in 3% of the candidate lists it was in; the other nine
  relays that were candidates in a third of the lists or more had it in 55 to 96%. The stock cut does not look at the value.
- **The harm lasts about a minute after the relay has left the set.** Per second of the stock
  downloads:

| Relay `0x9c2a…` | Seconds | Median Mbit/s | Seconds without data | Ping median |
| --- | --- | --- | --- | --- |
| In the set of the latest rebuild | 587 | 3.11 | 26% | 173 ms |
| Left 0 to 10 s ago | 1,306 | 0.10 | 47% | 521 ms |
| Left 10 to 30 s ago | 1,592 | 0.00 | 60% | 648 ms |
| Left 30 to 60 s ago | 2,215 | 0.00 | 55% | 402 ms |
| Left 60 to 120 s ago | 776 | 6.62 | 31% | 153 ms |
| Not in the set for 120 s | 2,947 | 9.53 | 5% | 140 ms |

  The ping median is over the answered pings. The look back for "left" crosses worker restarts.

  This fits the exit using up reply paths it was handed earlier, and it is why one appearance spoils
  most of a 90 s download. It also means a lower weight inside the set is not enough: the relay has
  to stay out.

## What this changes in the root-cause entry

- **Suggested fix 1 (rank the cut by value) is confirmed** as a code change, on one exit and one night.
- **Suggested fix 2 (keep members, change one slot at a time) is not needed for throughput here.**
  It removes the rotation, and that made no measurable difference once the poor relay was out.
- **"Three relays carry most of the damage" does not hold tonight.** `0xa641…` and `0x0db3…` were in
  many good sets (`0x0db3…` in most `rank` sets); tonight it is `0x9c2a…` alone.
- **Return candidates often have no latency.** Of the 24,239 candidate lists logged, 72% had no
  candidate with a latency, 5% one or two, 23% three or more. (This is the latency field the patch
  logs, which may not be exactly what the stock cut counts as measured.)

## Not shown

- **Other exits, other nights.** One exit, 3 hours 49 minutes, one relay population.
- **What happens when no candidate is clearly worse.** The changed cuts work here because the
  planner's value separates the poor relay. A relay that loses replies without its value dropping
  would still be chosen; fixes 3 to 5 of the root-cause entry address that and were not tested.
- **Nine passes (of 52) in which all connected clients but one at most got under 80 MB at once** (S2
  pass 8, T1 pass 5, T2 passes 5 and 6, T3 pass 6, U1 passes 2 and 4, U3 passes 2 and 6; five or six
  clients were connected in each). They hold 18 of the 20
  downloads under 60 MB on the changed cuts (outside them: `rank` 56 downloads, 2 under
  60 MB; `sticky` 90 downloads, lowest 78.2 MB). Whatever caused them is shared by all clients: the
  exit, a relay all sets use, or the origin. Not examined; nothing was read on the exit or relays.
- **Why the relay loses replies**, and whether it drops or delays them.
- **Why a short stay hurts for a minute.** The exit's use of older reply paths is an inference from
  the client side.
- **Order effects.** Each pair of clients ran each variant once in T and once in U (clients 1, 2 and 5, 6
  in a different order, clients 3 and 4 in the same), but a variant change restarts the worker, so every round starts between a few and about 20 minutes
  after a restart. A client that ran for hours was not tested.
- **The patch is a test patch**, not a proposal for merging: it reads a file, keeps a map behind a
  mutex and adds log lines.
- The exit reported 6 to 8 of its 8 slots in use (its `connected` field) at 50 of the 53 connects that recorded it; up to six
  of them were these clients.

## Files

| File | Content |
| --- | --- |
| `downloads.tsv` | One line per connected download: round, pass, client, variant, MB, reply-set rebuilds in its 90 s, distinct relays in them, set changes, share of rebuilds with `0x9c2a…`, curl exit (-15: stopped at the 90 s deadline) |
| `summary.txt` | The summaries `analyze.py` prints: by round and variant, by presence of the relay, how often each candidate had a value of 0.25 or more, how many candidates of a list had a latency, and the passes in which the clients dipped together |
| `after-relay.tsv` | The per-second table above (`after_relay.py`) |
| `../../repro/reply-set-fix/` | `cut-variants.diff` (the patch), `analyze.py`, `after_relay.py` |
| `../../repro/reply-set-floor/drive.py` | The driver: `install` (the built binaries), `variant` (the cut per client), `passes` (synchronised downloads), `collect` |

Raw data (worker logs, recorder output; contains addresses) is in the bench run directory under
`data/classes/`, not in git.
