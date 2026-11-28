"""Top up the Safes of a bench run's clients from the funding Safe: topup.py RUN WXHOPR INFO_FILE [N].

INFO_FILE holds, per client, a line '== clientN' followed by the JSON of `balance`'s info
(with safe_address). N numbers the top-up in the journal's purpose; default 1. Every transfer goes through the bench's transaction journal.
"""
import json, re, sys
from gvpn_bench.finance.wallet import WXHOPR_TOKEN, Journal, connect_chain, load_funding_source, safe_call, token_contract
from gvpn_bench.runs import load_user_config, open_run

user = load_user_config()
run = open_run(sys.argv[1], user)
amount = sys.argv[2]
w3 = connect_chain()
source = load_funding_source(user.funding_key_file)
token = token_contract(w3)
journal = Journal(run)
journal.reconcile(w3)
print("funding Safe holds", w3.from_wei(token.functions.balanceOf(source.safe).call(), "ether"), "wxHOPR")
for name, text in re.findall(r"== (client\d+)\n(\{.*\})", open(sys.argv[3]).read()):
    safe = w3.to_checksum_address(json.loads(text)["safe_address"])
    purpose = f"topup:{name}:wxhopr:{sys.argv[4] if len(sys.argv) > 4 else 1}"
    if journal.confirmed(purpose):
        print(name, "already topped up"); continue
    before = token.functions.balanceOf(safe).call()
    data = token.functions.transfer(safe, w3.to_wei(amount, "ether"))._encode_transaction_data()
    journal.send(w3, source.account, purpose, safe_call(w3, source.safe, source.account, WXHOPR_TOKEN, data))
    after = token.functions.balanceOf(safe).call()
    print(name, "Safe", w3.from_wei(before, "ether"), "->", w3.from_wei(after, "ether"))
