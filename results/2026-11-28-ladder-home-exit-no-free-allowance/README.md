# 2026-11-28: ladder of 1 to 6 concurrent clients on a home exit without free allowance (client 1.2.1)

**Question:** how much does the exit Bonnie Prince Charlie carry for 1 to 6 clients downloading at the
same time, while it serves nothing before a client's deposit is confirmed?

**Measured:** one bench ladder (gnosis_vpn-bench at `224d06f`), 21:10 to 21:19 UTC, production network
`piz-palu-prod`. 6 throwaway clients (DigitalOcean fra1, c-4) and one origin (c-2). In rung N, clients
1 to N start a 200 MB download from the origin through the tunnel at the same moment; it is stopped
after 90 s; one ping per second to 9.9.9.9 runs beside it. One pass.

**Exit:** `0xe7fd…b2fc`, hoprd 5.0.7, behind a home connection, with `max_predeposit_packets = 0`
since 17:32:58 UTC (as reported by the exit's operator).

**Client:** snapshot package `1.2.0+20261128011005`, which reports version 1.2.1. Release 1.2.0 was
not used because it does not connect to this exit with this setting (see
`../2026-11-28-connect-time-no-free-allowance/`).

**Repository commit:** `3af8fc7`.

## Result

![Download speed of every client over time, by concurrent clients](charts/overview.png)

_One column per rung (1 to 5 clients at once, rung 6 not measured), one stripe per client, time from
bottom to top; the colour is that client's Mbit/s in each second, and Σ is the rung's total. Red is a second
with 0 Mbit/s. Rendered
by gnosis_vpn-bench at `224d06f` from the recording._

| Clients at once | Total Mbit/s | Per client Mbit/s | Ping mean per client (ms) | Status |
| --- | --- | --- | --- | --- |
| 1 | 9.39 | 9.39 | 729 (10% lost) | measured |
| 2 | 21.52 | 10.77, 10.75 | 596, 620 (3.3%, 2.2% lost) | measured |
| 3 | 28.33 | 10.80, 10.21, 7.32 | 500, 502, 539 | measured |
| 4 | 31.18 | 7.71, 8.13, 8.22, 7.12 | 585, 579, 591, 584 | measured |
| 5 | 30.91 | 6.90, 7.88, 6.69, 5.38, 4.06 | 667, 659, 692, 829, 1346 | measured |
| 6 | not measured | | | failed: `control_timeout` of client 6 |

No download was complete: each was stopped at the 90 s deadline, as the test intends at these rates.

- **The total stops growing at about 31 Mbit/s, reached with 4 clients.** With 5 clients the total is
  the same and the share per client falls to 4.1 to 7.9 Mbit/s, with ping means of 0.7 to 1.3 s.
- **The newest client of a rung starts late.** Client 3 received nothing in the first 2 s of rung 3,
  client 4 in the first 4 s of rung 4 and client 5 in the first 12 s of rung 5. Over the 78 s in which
  it received data, client 5 ran at about 4.7 Mbit/s, not 4.1. In rung 2 the two clients received
  nothing in the last 3 and 2 s.
- **Alone or in a pair, a client gets 9.4 to 10.8 Mbit/s;** the third of three gets 7.3.
- **The ping means of rungs 1 and 2 are raised by slow replies:** 18, 15 and 16 replies of 1 s or
  more out of 81, 87 and 88, the longest 5.6, 3.3 and 3.7 s. The medians are 137, 322 and 311 ms
  there, against about 580 ms in rung 4.
- **Client 6 never connected** (`control_timeout`: not connected after 240 s), so rung 6 did not
  run. At the timeout it was in the phase `VerifyPing`, which by its name is the ping through the tunnel, with the probe
  `ready` and the route `routable`; its worker had logged two probe timeouts (`check=Version` at
  21:07:30, `check=Load` at 21:08:33 UTC). The exit's slot count went from 5 to 6 in use at rung 3
  while 5 clients were connected. Why the ping did not pass was not found; the full worker log was not
  kept.
- **The clients were not the limit of the total.** Clients 1 and 2 carried 10.2 to 10.8 Mbit/s each in
  rungs 2 and 3 and 6.9 to 8.1 with less CPU in rungs 4 and 5; clients 3 to 5 are machines of the same
  size. CPU busy was 12 to 31% of 4 vCPUs on average over the rungs. Direct downloads from the origin without the VPN ran at 333 to 492 Mbit/s.

| Client | Time to connect (s) | Idle tunnel ping before rung 1: mean (ms), answered of 30 |
| --- | --- | --- |
| 1 | 177.5 | 125, 30 |
| 2 | 82.1 | 112, 30 |
| 3 | 82.1 | 183, 27 |
| 4 | 82.2 | 136, 29 |
| 5 | 60.6 | 189, 25 |
| 6 | `control_timeout` | not measured |

All six clients were told to connect at the same time, as first connects of new identities; the times
are those the bench recorded, from the connect command to `connected`.

## Not shown

- **One pass.** It cannot separate the exit's own limit (its home uplink, its CPU) from the relay
  paths or from changes of the network during the 9 minutes.
- **What limits the total at 31 Mbit/s.** Nothing was read on the exit or the relays.
- **6 clients.** The exit showed 5 or 6 of 20 slots in use, so the missing client is not a full exit.
- **The effect of `max_predeposit_packets = 0` on throughput.** No ladder was run on this exit with
  the default allowance and this client.
- **Where the money went.** The clients were funded with 1352.1 wxHOPR and returned 1075.0; 277.1 was
  not returned, for 1.37 GB transferred. It was not broken down into deposits, payment pools and
  channels.

## Files

| File | Content |
| --- | --- |
| `ladder.tsv` | Per rung and client: Mbit/s, bytes, ping mean and loss, CPU mean |
| `charts/overview.png` | The chart above, as rendered by the bench for its report |
| `clients.tsv` | Per client: time to connect, idle tunnel ping, direct download without the VPN |

The full recording (`result.json`, per-second charts) is in the private results repository under
`runs/2026-11-28--21-10-19/` and `reports/2026-11-28--21-02-02/`.
