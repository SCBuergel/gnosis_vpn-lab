"""Per second of the stock-cut downloads: speed and ping by how long ago a relay was in the reply set.

    after_relay.py RUN_DATA_DIR SETS_FILE [RELAY_PREFIX]

RUN_DATA_DIR  a bench run's data/classes folder (floors.jsonl and <label>/passNN-clientN.json)
SETS_FILE     the reply-set rebuilds written by analyze.py --sets
RELAY_PREFIX  default 0x9c2a

Every second of a download is put into one class: the relay is in the set of the latest rebuild,
or it left the set so many seconds ago (looking back at most 120 s, also across a restart of the
worker). Downloads made while the client was not connected (curl 28 in under 30 s) are left out.
The ping median is over the answered pings.
"""

import bisect
import collections
import glob
import json
import os
import statistics
import sys

run_dir, sets_file = sys.argv[1], sys.argv[2]
relay = sys.argv[3] if len(sys.argv) > 3 else "0x9c2a"
with open(sets_file) as handle:
    sets = {client: [(when, set(members)) for when, members in found] for client, found in json.load(handle).items()}
times = {client: [when for when, _ in found] for client, found in sets.items()}
with open(os.path.join(run_dir, "floors.jsonl")) as handle:
    switches = [json.loads(line) for line in handle]


def variant(client: str, when: float) -> str:
    name = "packaged"
    for switch in switches:
        if switch["at"] <= when and client in switch["clients"] and "variant" in switch:
            name = switch["variant"]
    return name


CLASSES = [
    "in the set now",
    "left 0 to 10 s ago",
    "left 10 to 30 s ago",
    "left 30 to 60 s ago",
    "left 60 to 120 s ago",
    "not in the set for 120 s",
]
rates = collections.defaultdict(list)
pings = collections.defaultdict(list)
for path in glob.glob(os.path.join(run_dir, "[A-Z]*", "pass*-client*.json")):
    if os.path.basename(os.path.dirname(path)) == "BASE":
        continue
    client = os.path.basename(path).split("-")[1][:-5]
    with open(path) as handle:
        download = json.load(handle)
    if variant(client, download["start"]) != "stock":
        continue
    if download["curl_exit"] == 28 and download["end"] - download["start"] < 30:
        continue  # the client was not connected
    rtt = {round(ping["sent_at"]): ping.get("rtt_ms") for ping in download["pings"]}
    samples = download["samples"]
    for before, after in zip(samples, samples[1:], strict=False):
        when = after["at"]
        rate = (after["bytes"] - before["bytes"]) * 8 / 1e6 / (after["at"] - before["at"])
        latest = bisect.bisect_right(times[client], when) - 1
        if latest < 0:
            continue
        index = latest
        while index >= 0 and when - sets[client][index][0] < 120 and relay not in sets[client][index][1]:
            index -= 1
        if relay in sets[client][latest][1]:
            name = CLASSES[0]
        elif index < 0 or when - sets[client][index][0] >= 120:
            name = CLASSES[5]
        else:
            gone = when - sets[client][index + 1][0]
            name = CLASSES[1] if gone < 10 else CLASSES[2] if gone < 30 else CLASSES[3] if gone < 60 else CLASSES[4]
        rates[name].append(rate)
        if rtt.get(round(when)) is not None:
            pings[name].append(rtt[round(when)])
print(f"relay {relay}\tseconds\tmean_mbps\tmedian_mbps\tshare_of_seconds_without_data\tping_median_ms")
for name in CLASSES:
    found = rates[name]
    if found:
        ping = f"{statistics.median(pings[name]):.0f}" if pings[name] else "-"
        still = sum(rate == 0 for rate in found) / len(found)
        print(
            f"{name}\t{len(found)}\t{statistics.mean(found):.2f}\t{statistics.median(found):.2f}\t{still:.2f}\t{ping}"
        )
