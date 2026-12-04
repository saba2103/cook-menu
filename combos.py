"""Pick a breakfast + dinner from the "Combos" tab: full combinations already
sent to the cook, instead of building meals dish by dish.

Rules (from Saba):
- no rice dish for both breakfast and dinner on the same day
  (exception, per Saba: pongal with sambar may be followed by a rice dinner)
- if last night's dinner had rice, no rice breakfast (e.g. pongal) today
- no rice dinner two nights in a row
- a breakfast marked "sambar for dinner" is followed by a "sides only" dinner
- a combo isn't repeated within `no_repeat_days`
- variety: a breakfast/dinner "family" (idli, dosa, pongal, poori...) used in the
  last 2 days is less likely, one not had for a week is more likely
- breakfast and dinner don't share a dish (e.g. omelette in both)
"""
import random
import re
from datetime import datetime, timedelta

YES = ("yes", "y", "true", "1")


def parse_combos(rows):
    combos = []
    for row in rows:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        menu, meal = row.get("menu", ""), row.get("meal", "").lower()
        if not menu or meal not in ("breakfast", "dinner") or row.get("skip", "").lower() in YES:
            continue
        try:
            times = float(row.get("times sent") or 0)
        except ValueError:
            times = 0
        combos.append({
            "meal": meal,
            "menu": menu,
            "rice": row.get("rice", "").lower() in YES,
            "carry": row.get("sambar for dinner", "").lower() in YES,
            "sides_only": row.get("sides only", "").lower() in YES,
            "weight": 1 + min(times, 5),  # favourites come up a bit more often
        })
    return combos


STAPLE = re.compile(r"chapati|chutney|^dosa$|^idli$|sambar|rasam|^rice$")


def items(c):
    """Dish names in a combo without quantities: 'Egg curry (2 eggs)' -> 'egg curry'."""
    return {re.sub(r"\(.*?\)", "", x).strip().lower() for x in c["menu"].split("+") if x.strip()}


def family(menu):
    first = menu.split("+")[0].strip().lower()
    return re.sub(r"\(.*?\)", "", first).split()[0] if first else ""


def pick(combos, history_rows, for_date, settings):
    gap = int(settings.get("no_repeat_days", 5))
    rng = random.Random(for_date.isoformat())
    last_served = {}
    for r in history_rows:
        if r["date"] >= for_date.isoformat():
            continue
        for m in r["dishes"].split(" | "):
            last_served[m] = max(last_served.get(m, ""), r["date"])
    yday = (for_date - timedelta(days=1)).isoformat()
    # Previous cooking day (Saturday counts as the day before Monday).
    prev = max((r for r in history_rows if r["date"] < for_date.isoformat()), key=lambda r: r["date"], default=None)
    prev_dinner_rice = bool(prev and (prev.get("dinner_rice") or "").lower() in YES)

    def fresh(c):
        d = last_served.get(c["menu"])
        return not d or (for_date - datetime.fromisoformat(d).date()).days >= gap

    # When did we last have each "family" (first word: idli, dosa, pongal, poori...)?
    family_last = {}
    for r in history_rows:
        if r["date"] < for_date.isoformat():
            for m in r["dishes"].split(" | "):
                f = family(m)
                family_last[f] = max(family_last.get(f, ""), r["date"])

    def variety(c):
        d = family_last.get(family(c["menu"]))
        if not d:
            return 3.0
        days = (for_date - datetime.fromisoformat(d).date()).days
        return 0.3 if days <= 2 else (3.0 if days >= 7 else 1.0)

    def choose(cands):
        pool = [c for c in cands if fresh(c)] or sorted(cands, key=lambda c: last_served.get(c["menu"], ""))[:3]
        if not pool:
            return None
        return rng.choices(pool, weights=[c["weight"] * variety(c) for c in pool])[0]

    recent_bf = set()
    for r in history_rows:
        if 0 < (for_date - datetime.fromisoformat(r["date"]).date()).days <= 2:
            for m in r["dishes"].split(" | "):
                recent_bf |= {i for i in items({"menu": m}) if not STAPLE.search(i)}
    bf_cands = [c for c in combos if c["meal"] == "breakfast"
                and not (prev_dinner_rice and (c["rice"] or c["carry"]))]
    # No same chutney at breakfast on back-to-back cooking days.
    last = max((r for r in history_rows if r["date"] < for_date.isoformat()), key=lambda r: r["date"], default=None)
    last_chutney = {i for i in items({"menu": last["dishes"].split(" | ")[0]}) if "chutney" in i} if last else set()
    bf_cands = [c for c in bf_cands if not (items(c) & last_chutney)] or bf_cands
    breakfast = choose([c for c in bf_cands if not (items(c) & recent_bf)] or bf_cands)

    dn_cands = [c for c in combos if c["meal"] == "dinner"]
    if breakfast and breakfast["carry"]:
        dn_cands = [c for c in dn_cands if c["sides_only"]]
    else:
        dn_cands = [c for c in dn_cands if not c["sides_only"]]
        # Exception: pongal with sambar may be followed by a rice dinner.
        sambar_bf = breakfast and any(i.startswith("sambar") for i in items(breakfast))
        if (breakfast and breakfast["rice"] and not sambar_bf) or prev_dinner_rice:
            dn_cands = [c for c in dn_cands if not c["rice"]]
    # Soft rule: don't serve a main dish (e.g. vaazhakkai fry) again within 2 days.
    recent = set()
    for r in history_rows:
        if 0 < (for_date - datetime.fromisoformat(r["date"]).date()).days <= 2:
            for m in r["dishes"].split(" | "):
                recent |= {i for i in items({"menu": m}) if not STAPLE.search(i)}
    dn_cands = [c for c in dn_cands if not (items(c) & recent)] or dn_cands
    if breakfast:  # don't repeat a dish (e.g. omelette, egg curry) in both meals
        dn_cands = [c for c in dn_cands if not (items(c) & items(breakfast))] or dn_cands
    dinner = choose(dn_cands)
    return breakfast, dinner


def build_message(breakfast, dinner, settings, for_date):
    labels = settings.get("meal_labels", {})
    bullet = settings.get("bullet", "- ")
    lines = [settings.get("header", "Menu for {day} {date}:").format(
        date=for_date.strftime("%d/%m"), day=for_date.strftime("%A"))]
    for meal, combo in (("Breakfast", breakfast), ("Dinner", dinner)):
        if not combo:
            continue
        items = [x.strip() for x in combo["menu"].split("+") if x.strip()]
        if meal == "Dinner" and breakfast and breakfast["carry"]:
            items.insert(0, "Sambar (from morning)")
        lines += ["", labels.get(meal, f"*{meal}*")] + [f"{bullet}{x}" for x in items]
    if settings.get("footer"):
        lines += ["", settings["footer"]]
    return "\n".join(lines)
