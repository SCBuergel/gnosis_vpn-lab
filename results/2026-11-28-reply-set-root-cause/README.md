# 2026-11-28: root cause of the uneven service of hoprnet#8778, with two tests of client settings

**Question:** is [hoprnet#8778](https://github.com/hoprnet/hoprnet/issues/8778) right, what in the
client produces it, and can a setting the client already has fix it?

**Done:**

1. Read the path planner the snapshot client is built on (hoprnet `470809c`: `transport/hopr/src/path/`
   `planner.rs` and `selector.rs`, `transport/hopr/src/protocol/surb_telemetry.rs`; crates `hopr-api`
   6.1.0 and `hopr-network-graph` 0.13.0).
2. Checked what the code predicts against the logs of the run behind the issue
   (`../2026-11-28-portugal-session-classes/`, 120 downloads).
3. Two tests on 4 new throwaway clients (DigitalOcean fra1, c-4) on GVPN-POR-1, 22:51 to 23:48 UTC,
   snapshot package `1.2.0+20261128011005` (client 1.2.1): 96 downloads of 90 s, 4 at a time. 7 of them
   are left out because the client was not connected (the exit refused its registration,
   `http_404_register`).

**Repository commit:** `c5876f7` plus the scripts added in the commit that adds this folder.

## Result

**The issue's main claim holds; its finding 1 does not.**

| Claim of the issue | Verdict | Basis |
| --- | --- | --- |
| The reply path set decides a client's throughput | holds | code, logs of both runs |
| 1. Very high weights (1.06 to 9.63) on some reply paths | **wrong** | the values are written like `5.27e-6` and are all below 0.0001; the script dropped the exponent |
| 2. Rotating sets keep drawing unproven relays | holds, mechanism found | `prune_for_consistency`, shuffled traversal |
| 3. Dead verdicts flap | holds, mechanism found | `revive_by_reply` keeps no memory |
| 4. A slow set is never judged | holds, mechanism found | members are ranked by probe latency only |
| Why a set is fixed or rotating ("not found") | found | 3 measured candidates or fewer |

### What the client does

The reply path set is built by the client for the exit, every 5 s, in these steps:

1. **Candidates.** Every relay with a funded channel from the exit and a connection to the client.
   For GVPN-POR-1 these were 8 relays in the evening run.
2. **Cut to 3.** The installer-shipped configuration sets `min_paths_anonymity_floor = 3` (the
   client's own preset is 0, no cut). `prune_for_consistency` keeps the 3 candidates with the lowest
   measured latency. A candidate counts as measured only when both of its edges have a latency, and
   the edge exit to relay gets one only from a loopback probe client, exit, relay, client that came
   back.
3. **Fill.** If fewer than 3 candidates are measured, the free slots are filled with unmeasured ones
   in the order the graph traversal returns them, and "the traversal shuffles each node's edges, so
   every search is a fresh draw" (`selector.rs`). This is the rotation.
4. **Weights.** Inside the 3, a reply path is drawn by weight. Every unmeasured candidate gets the
   same weight (0.1667), whatever it delivers. Weights are flattened (`return_path_weight_temper =
   0.5`) and 10% of the draws ignore them (`return_path_exploration`).
5. **Verdicts.** A relay that loses enough reply races is judged dead and leaves the candidates. After
   60 s the verdict lapses into probation (weight about a thousandth), one probe goes out, and a
   single reply through it removes every trace of the verdict (`revive_by_reply`).

So membership of the set never depends on whether a relay delivers replies, except for the dead
verdict. Delivery of real traffic does enter the weight, but it is measured against the same edge's
own peak (`surb_delivery_rate`), so a relay that always loses the same share reads as healthy.

### What the logs show

- **Fixed means 3 measured candidates, in every case.** All 30 downloads of the morning run with a
  fixed set had no unmeasured candidate in any rebuild, the poor set on GVPN-GER-1 included. Of the
  88 with a rotating set, 85 had unmeasured candidates; in the other 3 a measured member changed once.
- **A slot is often held by a relay the weights reject.** In the morning run 1,761 of 7,173 reply-set
  rebuilds (25%) had at least one of the three candidates at a weight below 0.01, 199 of them two or
  three. These are the values the issue misread as high weights. Morning downloads on GVPN-POR-1 with
  a rotating set: median 32.8 MB when this was rare (under 0.05 such candidates per rebuild, 24
  downloads), 12.5 MB when it was frequent (0.5 or more, 21 downloads).
- **Three relays carry most of the damage.** Morning run, GVPN-POR-1, 100 downloads: with `0xa641…`
  at 20% or more of the set's weight the median was 13.8 MB (15 downloads), against 98.9 MB with it
  under 5% (25); `0x0db3…` 11.7 MB (10) against 85.7 MB (30). `0x9c2a…` reached a share of 5% in only 2 downloads
  (it is under a verdict nearly all the time), and its share still correlates with the result
  (Spearman -0.58). This is correlation over one morning.
- **Verdicts churn.** In the 57 minutes of the evening run the four clients logged 100, 112, 66 and 39
  dead verdicts and 29, 46, 35 and 29 revivals.
- **The evening run reproduces the issue.** All 44 downloads on shipped settings had rotating sets
  (the clients were restarted at most about 15 minutes before). With under 0.5 unmeasured candidates per
  rebuild the median was 90.1 MB (5 downloads), with 0.5 to 1.5 it was 22.0 MB (28), above that
  29.5 MB (11).

### Tests of client settings

MB in 90 s, lowest / median / highest; about 105 MB is the cap. The groups were swapped between the
two phases of each test.

| Test | Setting | Downloads | MB: lowest / median / highest | At 60 MB or more |
| --- | --- | --- | --- | --- |
| 1 | shipped (cut to 3) | 22 | 0.0 / 38.0 / 98.9 | 8 |
| 1 | no cut (`min_paths_anonymity_floor = 0`) | 24 | 0.0 / 12.1 / 66.3 | 1 |
| 2 | shipped | 21 | 0.0 / 21.4 / 93.8 | 2 |
| 2 | no cut, weights not flattened (`return_path_weight_temper = 1.0`), `return_path_exploration = 0.02`, `edge_penalty = 0.1` | 22 | 0.0 / 11.1 / 89.9 | 4 |

Median per client and phase:

| Client | Test 1, phase 1 | Test 1, phase 2 | Test 2, phase 1 | Test 2, phase 2 |
| --- | --- | --- | --- | --- |
| 1 | shipped 14.1 | no cut 13.1 | shipped 15.5 | alternative 7.6 |
| 2 | shipped 44.3 | no cut 20.1 | shipped 28.7 | alternative 6.3 |
| 3 | no cut 2.6 | shipped 35.0 (4) | alternative 14.3 (4) | shipped 86.3 (3) |
| 4 | no cut 31.6 | shipped 88.7 | alternative 75.2 | shipped 19.4 |

- **Removing the cut makes it worse.** Median 12.1 against 38.0 MB, and worse or equal for each of
  the four clients. Replies are then spread over all 8 candidates, the lossy ones included.
- **The second set of settings does not help either.** Median 11.1 against 21.4 MB. Client 4 did well
  on it (75.2 MB), but it also did well on shipped settings in the phase before (88.7 MB).
- **No setting tested fixes the problem.** What separates good from poor downloads is which relays
  carry the replies, and no existing setting makes the client choose them by delivery.

## Suggested fixes

In the order of expected effect. None was tested as a code change.

1. **Choose the members of the reply set by delivery, not by probe latency.** In
   `prune_for_consistency` and `take_relayer_diverse`, rank by the weight the draw uses, and never give
   one of the `floor` slots to a candidate below `PLAUSIBLE_WEIGHT_FRACTION` of the best while a
   plausible one is left out.
2. **Do not fill free slots in shuffled order.** Keep a member for as long as it returns replies and
   change at most one slot per rebuild. Better still, measure first: on session start, send the
   loopback probe client, exit, relay, client for every return candidate (8 here), so that the set does
   not depend on which probes happened to run.
3. **Make steady partial loss visible.** `surb_delivery_rate` divides an edge's return ratio by that
   edge's own peak. Compare it with the best sibling candidate of the same session instead: the
   balancer's surplus is the same for all of them and cancels.
4. **Give verdicts a memory.** Lengthen probation with every repeat for the same relay and ask for
   more than one reply before a full revival. Every verdict also makes the exit drop its SURB stock
   (`SURB generation advanced`), so the churn itself costs replies.
5. **Use reply delay.** The poor fixed set on GVPN-GER-1 was the three lowest in probe latency while
   pings through it took about 3 s. The lateness the reply races already measure could feed the weight.
6. **Operations.** Look at `0xa641…`, `0x0db3…` and `0x9c2a…` (`test.ddns.hopr.online`). With only 8
   return candidates for this exit, three poor ones are a large share; more channels from the exit to
   relays that deliver would dilute them.
7. **gnosis_vpn-client.** Keep the shipped cut to 3 until the planner is changed; on this exit it was
   better than no cut.

## Not shown

- **Why these relays lose replies, or whether the exit fails to send them.** Still nothing was read
  on relays or exits.
- **The candidates before the cut.** The selector's trace lines were requested
  (`hopr_transport::path::selector=trace`) and the snapshot build wrote none. The steps above are
  read from the code; the logs show only the retained candidates and their weights. That an unmeasured
  candidate has the weight 0.1667 is inferred: it is the one weight that 21% of all logged candidates share,
  and no member of a fixed set has it.
- **Settings tests:** one evening, 4 clients, 6 downloads per client and phase, every phase starting
  a few minutes after a restart of the client. Client differences are as large as the differences
  between settings. The tests show that these settings do not fix the problem, not how much worse
  they are.
- **Client 3 in the evening run** was refused by the exit after three of four restarts and missed 7
  downloads.
- **The relay figures** are correlations within one morning run; the evening run had other relays in
  the candidates (`0x2598…`, `0xe7c9…`, `0x00ad…`) and is too small for the same table.
- **A fixed set on good relays stays the best case** (median 103 MB in the morning run). None occurred
  in the evening run, so tonight has no control for it.

## Files

| File | Content |
| --- | --- |
| `classify-morning.tsv`, `classify-evening.tsv` | Per download: distinct relays in the reply set, unmeasured and near-zero candidates per rebuild. The evening file holds the downloads on shipped settings only |
| `relay-effect-morning.tsv` | Per relay: median MB of the downloads with its share of the set's weight at 20% or more and under 5%, and the rank correlation |
| `summary-evening.tsv` | One line per download of the two tests, columns as in `../2026-11-28-portugal-session-classes/summary.tsv`; P1 and P2 are test 1, P3 and P4 test 2; clients 1 and 2 are on shipped settings in P1 and P3, clients 3 and 4 in P2 and P4 |
| `../../repro/reply-set-floor/` | `drive.py` (settings per client, synchronised downloads), `rec.sh`, `classify.py`, `relay_effect.py` |

Raw data (worker logs, recorder output; contains addresses) is in the bench run directories under
`data/classes/`, not in git.
