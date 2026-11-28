#!/bin/bash
# Per-second recorders on one client, for the whole test. Run as root:
#   rec.sh PING_TARGET ORIGIN_ADDRESS CTL_USER OUT_DIR
# Writes ping.log (one ping per second, epoch timestamps), wg.log (WireGuard
# counters per second), ss.log (TCP state of connections to the origin per
# second), ctl.log (status, nerd-stats and telemetry every 5 s).
PT=$1; ORIGIN=$2; CTL_USER=$3; OUT=$4
mkdir -p "$OUT"; cd "$OUT" || exit 1
trap 'kill 0' EXIT

ping -n -D -O -i 1 -W 5 "$PT" >> ping.log 2>&1 &

while true; do
  echo "### $(date +%s.%N)"; wg show all dump 2>&1
  sleep 1
done >> wg.log &

while true; do
  echo "### $(date +%s.%N)"; ss -Htin "dst $ORIGIN" 2>&1
  sleep 1
done >> ss.log &

while true; do
  for c in status nerd-stats telemetry; do
    echo "### $(date +%s.%N) $c"
    timeout 10 runuser -u "$CTL_USER" -- gnosis_vpn-ctl -o json $c 2>&1
  done
  sleep 5
done >> ctl.log &

wait
