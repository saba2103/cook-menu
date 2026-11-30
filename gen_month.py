import csv, json, sys, re
sent, plan, tpl, out = sys.argv[1:5]
BREAD = re.compile(r"chapati|paratha|parotta|poori|puri|dosa|idli|appam|roti|uthappam|pesarattu", re.I)
def rice_b(s): return bool(re.search(r"pongal|\brice\b", s, re.I))
def rice_d(s): return bool(s) and not BREAD.search(s)
data = {}
for r in csv.DictReader(open(sent)):
    data[r["date"]] = dict(k="sent", b=r["breakfast"], d=r["dinner"], n=r["note"],
        br=rice_b(r["breakfast"]), dr=rice_d(r["dinner"]), c="2 times" in r["breakfast"])
for r in csv.DictReader(open(plan)):
    if r["date"] in data: continue
    data[r["date"]] = dict(k="plan", b=r["breakfast"], d=r["dinner"], n="",
        br=r["breakfast_rice"]=="yes", dr=r["dinner_rice"]=="yes", c=r["sambar_for_dinner"]=="yes")
open(out,"w").write(open(tpl).read().replace("%%DATA%%", json.dumps(data, ensure_ascii=False)))
print(len(data))
