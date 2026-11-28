"""Fetch the path-set rebuilds, relay verdicts and loss reports of every client's worker log
into RUN/data/classes/paths/<client>.log.gz: pull-paths.py RUN"""
import sys
from concurrent.futures import ThreadPoolExecutor
from gvpn_bench.remote.inventory import host_for, load_inventory
from gvpn_bench.runs import load_user_config, open_run

run = open_run(sys.argv[1], load_user_config())
out = run.path / "data" / "classes" / "paths"
out.mkdir(parents=True, exist_ok=True)
user = run.config.profile().worker.user
CMD = (
    f"cat /home/{user}/.local/state/gnosisvpn/worker.log.* | grep -a -E "
    "'rebuilt weighted path collection|surb_telemetry: (relayer judged|dead verdict|relayer revived|probe out)"
    "|revived by a reply|loss_report|new announcement account|SURBs were wiped|starting gnosis_vpn-worker"
    "|surbs_not_returning|payment|deposit pool' | gzip -c"
)
def go(m):
    proc = host_for(run, m).popen(["bash", "-c", CMD])
    data = proc.communicate()[0]
    (out / f"{m.name}.log.gz").write_bytes(data)
    return f"{m.name}: {len(data)//1024} kB"
with ThreadPoolExecutor(8) as pool:
    for text in pool.map(go, [m for m in load_inventory(run) if m.role == "client"]):
        print(text)
