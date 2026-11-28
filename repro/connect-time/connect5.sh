#!/bin/bash
# Five fresh connects in a row: poll the status every 0.3 s, log every change, disconnect, pause, repeat.
D=/root/conn5; mkdir -p $D; cd $D
ctl(){ timeout 20 runuser -u vpn -- gnosis_vpn-ctl "$@"; }
ev(){ echo "$(date -u +%FT%T.%3NZ) $*" >> events.log; }
getent ahostsv4 api.curvy.box | awk '{print $1}' | sort -u > curvy-ips.txt
ev start-client; ctl start-client 60m >> events.log 2>&1
for i in $(seq 150); do ctl -o json status > st.json 2>/dev/null; python3 -c "import json,sys;d=json.load(open('st.json'))['data'];sys.exit(0 if d['run_mode']['type']=='running' and 'bonnie-prince-charlie-cp8u' in json.dumps(d['destinations']) else 1)" 2>/dev/null && break; sleep 2; done
ev worker-running
# Added after the run of 2026-11-28, whose balance-before.json said "channel list still loading".
for i in $(seq 30); do ctl -o json balance > balance-before.json 2>&1; grep -q '"available"' balance-before.json && break; sleep 2; done
for n in 1 2 3 4 5; do
  ev "run $n connect-issued"; ctl connect bonnie-prince-charlie-cp8u > /dev/null 2>&1; ev "run $n connect-returned"
  T0=$SECONDS; OK=0; PREV=
  while [ $((SECONDS-T0)) -lt 300 ]; do
    C=$(ctl -o json status 2>/dev/null | python3 -c "import json,sys;c=json.load(sys.stdin)['data']['connection'];p=c.get('pix') or {};print(c.get('type'),json.dumps(c.get('phase')),json.dumps(c.get('step')),json.dumps(p.get('phase')),p.get('chunks_committed'),p.get('chunks_paid'))" 2>&1)
    [ "$C" != "$PREV" ] && { echo "$(date -u +%FT%T.%3NZ) run $n $C" >> status.log; PREV=$C; }
    case "$C" in connected*) OK=1; break;; esac
    sleep 0.3
  done
  ev "run $n connected=$OK"
  if [ $OK = 1 ]; then ping -c 5 -i 0.3 -W 3 1.1.1.1 | tail -2 | tr '\n' ' ' >> events.log; echo >> events.log; fi
  ctl -o json status > status-end-$n.json 2>&1
  ev "run $n disconnect"; ctl disconnect > /dev/null 2>&1
  for i in $(seq 60); do ctl -o json status | grep -q '"type": "disconnected"' && break; sleep 1; done
  ev "run $n disconnected"; sleep 30
done
ctl -o json balance > balance-after.json 2>&1; ev done
