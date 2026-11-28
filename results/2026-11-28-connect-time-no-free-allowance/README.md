# 2026-11-28: time to connect to an exit that serves nothing before payment (5 connects, client 1.2.1)

**Question:** how long does a new connection take, step by step, when the exit passes no user data
before the client's deposit is confirmed?

**Measured:** 5 connects in a row from one client to the exit Bonnie Prince Charlie
(`0xE7FD…B2fc`, hoprd 5.0.7) on the production network, 20:53 to 20:59 UTC. The exit ran with
`max_predeposit_packets = 0` (no free allowance; the default is 10000 packets, about 14.5 MB). Each
run: `gnosis_vpn-ctl connect`, wait for `connected`, 5 pings through the tunnel, disconnect, 30 s
pause. The worker was started once, 6 s before run 1, and stayed up.

**Client:** snapshot package `1.2.0+20261128011005`, which reports version 1.2.1 (hopr-lib
5.0.0-rc.6), on a DigitalOcean machine in ams3, log level `info`. This build pays through a side-car
session to the exit (gnosis_vpn-client #1089) and holds user traffic until the exit serves (#1090).

**Repository commit:** `1facdca` plus the scripts added in the commit that adds this folder.

## Result

**Connected after 56.2, 32.5, 46.6, 46.6 and 46.5 s.** All 5 connects succeeded. Seconds per step,
counted from the connect command; rows in capitals are times since the connect command, the others
are durations.

| Step | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
| --- | --- | --- | --- | --- | --- |
| probe session opens | 4.2 | 1.2 | 1.3 | 1.2 | 1.2 |
| exit check until probe ready | 2.8 | 0.2 | 0.2 | 0.2 | 0.2 |
| registration session opens | 4.3 | 1.3 | 1.2 | 1.4 | 1.2 |
| WireGuard key registered | 0.7 | 0.1 | 0.1 | 0.1 | 0.1 |
| side-car session ready | 0.2 | 0.9 | 0.9 | 0.8 | 0.9 |
| data session opens | 2.6 | 1.5 | 1.5 | 1.5 | 1.5 |
| **TUNNEL UP AFTER** | **14.8** | **5.1** | **5.2** | **5.2** | **5.1** |
| wait before the proof starts | 10.9 | 6.6 | 6.9 | 9.3 | 8.2 |
| payment proof | 5.2 | 4.2 | 4.2 | 4.2 | 4.1 |
| proof done until relayer answers | not logged | 7.3 | 6.7 | 4.7 | 6.8 |
| **DEPOSIT RELAYED AFTER** | not logged | **23.2** | **22.9** | **23.4** | **24.2** |
| relayer answer until first data from exit | not logged | 8.1 | 8.5 | 8.6 | 11.1 |
| **FIRST DATA FROM EXIT AFTER** | **49.3** | **31.3** | **31.4** | **32.0** | **35.3** |
| first data until connected | 6.9 | 1.2 | 15.2 | 14.6 | 11.1 |
| **CONNECTED AFTER** | **56.2** | **32.5** | **46.6** | **46.6** | **46.5** |
| first tunnel ping timeout after | 33.0 | 23.3 | 23.5 | 23.4 | 23.3 |
| holding user traffic logged after | 52.1 | not logged | 42.5 | 42.5 | 42.4 |

The five pings after `connected`: 5 of 5 answered in runs 1, 3, 4 and 5 (average 75 to 94 ms), 1 of 5
in run 2.

- **Setting up the sessions takes about 5 s.** Four sessions are opened: probe, then registration
  and side-car (requested within 0.1 s of each other), then data. Probe, registration and data take
  1.2 to 1.5 s each from request to ready, the side-car about 2.2 s; it is ready 0.8 to 0.9 s after the
  registration has ended. In run 1, the first connect after the worker started, the requests for the
  probe, registration and side-car sessions were each repeated twice and the one for the data session
  once (`the Exit has not answered the session request — repeating it`), and the same steps took
  14.8 s.
- **Paying takes about 18 s from tunnel up to the relayer's answer.** The proof itself is 4.1 to
  4.2 s (5.2 s the first time, when its files are loaded). The 6.6 to 9.3 s between `deposit
  buffered` and the start of the proof are not explained by the log at this level. `deposit_buffer_period`
  is 500 ms. In run 1 this wait was 10.9 s, and the client logged `re-sent the requested SSA commitment
  parts` four times in it (19.2 to 29.0 s).
- **The exit serves 8 to 11 s after the relayer's answer.** According to the exit's journal (read by
  the exit's operator) it confirmed the deposits about 29, 31, 31 and 34 s after the connect command in
  runs 2 to 5, so about 6 to 10 s after the relayer's answer; the client saw the first data at most about 2.5 s
  after that.
- **The last step looks like a timeout, not work.** The first tunnel ping is sent when the tunnel is
  up, before anything is paid, and times out 18.2 s later in every run. In runs 3, 4 and 5 the client
  logged `holding user traffic until the exit confirms the payment` at 42.4 to 42.5 s, 7 to 11 s
  after data had started to arrive, and `connected` 4.1 s after that line in all three. In run 2
  `connected` came 1.2 s after the first data and that line was not logged; run 2 was 14 s faster.
- **Run 1: connected before the client knew it had paid.** The client logged `the Curvy relayer is
  unreachable` once and the relayer's answer only 62 s after the connect command, after the disconnect.
  The exit had confirmed the deposit at 20:53:55.7, 47 s after the connect command. So the
  submission arrived, and the client's later request to the relayer failed at the moment the side-car
  session closed, 0.7 s after `connected`. The payment pool fell by 29.707469256 wxHOPR over the five
  runs (41.805723592 in the balance read after the preceding test at 20:46 UTC and in the worker log,
  12.098254336 after run 5). Five deposits are 29.707223040; the remaining 0.000246216 is not
  explained. A sixth deposit would be 5.94, so nothing was paid twice.

## How the steps are read from the log

| Step | Log line of the client |
| --- | --- |
| Session opens | `new session request` to `session is ready`, in the order probe, registration, side-car, data |
| Exit check | to `probe ready` |
| WireGuard key registered | `client session ended` of the registration session |
| Side-car session ready | `relayer side-car open` |
| Wait before the proof, proof | `deposit buffered`; `Curvy proof timing … total_ms`, whose value is the proof and whose time is its end |
| Relayer answers | `aggregated Curvy PIX allocations … relayed=true` |
| First data from the exit | `inbound stall ended on its own` |
| Connected | `connection established successfully` |

## Not shown

- **One exit, one client, one evening, 5 runs.** The exit is behind a home connection; other exits
  and other relays may give other times. Run 1 differs from the rest and is the only cold start.
- **What the client does in the 6.6 to 9.3 s before the proof**, and whether it uses the side-car
  for it. Not visible at log level `info`.
- **Why `connected` follows the first data by 11 to 15 s in three runs and by 1.2 s in one.** The
  fixed times (42.4 to 42.5 s, then 4.1 s) suggest a ping timeout and a fixed wait; the client code was
  not read.
- **The same with a free allowance.** No run was made against this exit with the default allowance and
  this client, so the cost of `max_predeposit_packets = 0` in seconds is not measured.
- **Release 1.2.0.** It does not connect to this exit at all with this setting: in one attempt at
  20:35 UTC it logged `pix deposits held held=true` and no `pix deposits released` before the
  disconnect (the snapshot logs the release 2 to 5 s after the hold in every run here), every ping
  through the tunnel timed out, and it was stopped after 300 s in `verify_ping` with 0 bytes received.
  No file of that attempt is in this folder.
- The exit's confirmation times are given to the second and were reported by the exit's operator; no
  exit log is in this folder.

## Changes

- The check machine ran release 1.2.0 before and after; the snapshot was installed for these runs
  only. Nothing was changed on the exit by this test.
- Cost: 5 deposits of 5.941444608 wxHOPR from the client's payment pool, no top-up from the Safe.

## Files

| File | Content |
| --- | --- |
| `steps.tsv` | The table above |
| `milestones.tsv` | Every log line used, per run: seconds after the connect command, event, session id or value |
| `events.log` | The driver's own times (UTC): connect issued, connected, ping summary, disconnect |
| `status.log` | Every change of `gnosis_vpn-ctl status` during the connects (polled every 0.3 s): phase, step, payment state |
| `../../repro/connect-time/` | `connect5.sh` (driver, run on the client machine), `milestones.py` (the two tables from `events.log` and the worker log) |

The worker log contains addresses and is not in git.
