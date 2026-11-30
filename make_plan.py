"""Plan the next N weeks of menus with the combo rules and save plan.csv.

Usage: python make_plan.py [start YYYY-MM-DD] [weeks]
The nightly job uses plan.csv when it has a row for the day.
"""
import csv, json, os, sys
from datetime import date, timedelta
import combos as cb

HERE = os.path.dirname(os.path.abspath(__file__))
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

settings = json.load(open(os.path.join(HERE, "settings.json"), encoding="utf-8"))
start = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today() + timedelta(days=1)
weeks = int(sys.argv[2]) if len(sys.argv) > 2 else 4
off = [d.lower()[:3] for d in settings.get("cook_off_days", [])]
all_combos = cb.parse_combos(csv.DictReader(open(os.path.join(HERE, "combos.csv"), encoding="utf-8-sig")))
hist = [r for r in csv.DictReader(open(os.path.join(HERE, "history.csv"), encoding="utf-8"))
        if r["date"] < start.isoformat()]
plan = []
for i in range(weeks * 7):
    d = start + timedelta(days=i)
    if DAYS[d.weekday()] in off:
        continue
    b, n = cb.pick(all_combos, hist, d, settings)
    hist.append({"date": d.isoformat(), "dishes": f"{b['menu']} | {n['menu']}",
                 "dinner_rice": "yes" if n["rice"] else "no"})
    plan.append({"date": d.isoformat(), "day": d.strftime("%a"), "breakfast": b["menu"],
                 "dinner": n["menu"], "breakfast_rice": "yes" if b["rice"] else "no",
                 "dinner_rice": "yes" if n["rice"] else "no",
                 "sambar_for_dinner": "yes" if b["carry"] else "no"})
with open(os.path.join(HERE, "plan.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(plan[0].keys()))
    w.writeheader(); w.writerows(plan)
print(f"Planned {len(plan)} days from {start}")
