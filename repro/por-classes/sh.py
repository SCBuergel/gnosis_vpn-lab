"""Run a shell command on clients of a bench run: sh.py RUN CLIENTS 'command'."""
import sys
from concurrent.futures import ThreadPoolExecutor
from gvpn_bench.remote.inventory import host_for, load_inventory
from gvpn_bench.runs import load_user_config, open_run

run = open_run(sys.argv[1], load_user_config())
machines = [m for m in load_inventory(run) if sys.argv[2] == "all" and m.role == "client" or m.name in sys.argv[2].split(",")]
def go(m):
    r = host_for(run, m).run(["bash", "-c", sys.argv[3]], timeout_s=120)
    return f"== {m.name}\n{r.stdout}{r.stderr}"
with ThreadPoolExecutor(8) as pool:
    for text in pool.map(go, machines):
        print(text)
