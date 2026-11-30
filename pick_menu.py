"""Pick the cook's menu for the day and save it as plain text.

Reads the dish list (a Google Sheet shared as "anyone with the link",
or dishes.csv in this folder), avoids dishes served recently, and writes:
  menu.txt          - the message, readable
  menu_encoded.txt  - the same message, ready to put in a WhatsApp link
  history.csv       - what was picked, so it isn't repeated too soon
Only uses Python's standard library, so there is nothing to install.
"""
import csv
import io
import json
import os
import random
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
IST = timezone(timedelta(hours=5, minutes=30))
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def load_settings():
    with open(os.path.join(HERE, "settings.json"), encoding="utf-8") as f:
        return json.load(f)


def sheet_csv_url(url):
    """Turn a normal Google Sheets link into its CSV download link."""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m or "output=csv" in url or "format=csv" in url:
        return url
    gid = re.search(r"[#&?]gid=(\d+)", url)
    out = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv"
    return out + (f"&gid={gid.group(1)}" if gid else "")


def load_dishes(settings):
    url = (os.environ.get("SHEET_URL") or settings.get("sheet_url") or "").strip()
    local = os.path.join(HERE, "dishes.csv")
    text = None
    if url:
        try:
            with urllib.request.urlopen(sheet_csv_url(url), timeout=30) as r:
                fetched = r.read().decode("utf-8-sig")
            if "dish" in fetched.splitlines()[0].lower() and "<html" not in fetched[:500].lower():
                text = fetched
                with open(local, "w", encoding="utf-8") as f:  # backup copy
                    f.write(fetched)
            else:
                print("WARNING: sheet isn't shared as 'Anyone with the link'. Using last saved list.")
        except Exception as e:
            print(f"WARNING: couldn't read the sheet ({e}). Using last saved list.")
    if text is None:
        with open(local, encoding="utf-8-sig") as f:
            text = f.read()
    dishes = []
    for row in csv.DictReader(io.StringIO(text)):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name = row.get("dish", "")
        if not name:
            continue
        dishes.append({
            "dish": name,
            "course": (row.get("course") or "main").lower(),
            "meals": {m.strip().lower() for m in re.split(r"[,/]+", row.get("meal", "")) if m.strip()},
            "veg": (row.get("veg") or "yes").lower() in ("yes", "y", "true", "1", "veg"),
            "not_on": {d.strip().lower()[:3] for d in re.split(r"[,/ ]+", row.get("not on", "") or row.get("not_on", "")) if d.strip()},
            "skip": (row.get("skip") or "").lower() in ("yes", "y", "true", "1"),
            "carries": (row.get("carries to dinner") or row.get("carries") or "").lower() in ("yes", "y", "true", "1"),
            "qty": row.get("quantity") or row.get("qty") or "",
            "goes_with": {g.strip().lower() for g in (row.get("goes with") or row.get("goes_with") or "").split(",") if g.strip()},
        })
    return dishes


def load_history(today):
    path = os.path.join(HERE, "history.csv")
    last_served = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["date"] >= today.isoformat():
                    continue  # re-running today gives the same menu
                for dish in row["dishes"].split(" | "):
                    last_served[dish] = max(last_served.get(dish, ""), row["date"])
    return last_served


def goes_together(a, b, meal_dishes):
    """Can dishes a and b share a meal?

    If a dish lists "goes with" dishes from some course, only those can be
    picked for that course. Courses it doesn't mention are left free.
    """
    for x, y in ((a, b), (b, a)):
        if not x["goes_with"]:
            continue
        listed_here = {d["dish"].lower() for d in meal_dishes
                       if d["course"] == y["course"]} & x["goes_with"]
        if listed_here and y["dish"].lower() not in listed_here:
            return False
    return True


def pick(dishes, settings, last_served, for_date):
    """Return [(meal, [(dish, note), ...]), ...] for the day."""
    day = DAYS[for_date.weekday()]
    veg_only = day in [d.lower()[:3] for d in settings.get("veg_only_days", [])]
    gap = int(settings.get("no_repeat_days", 5))
    rng = random.Random(for_date.isoformat())
    used_today = set()
    result = []
    carried = []  # (dish, from_meal) made extra in an earlier meal, e.g. breakfast sambar
    for meal in settings.get("meals", ["Dinner"]):
        meal_dishes = [d for d in dishes if not d["meals"] or meal.lower() in d["meals"]]
        courses = []
        for d in meal_dishes:
            if d["course"] not in courses:
                courses.append(d["course"])
        # Courses whose dishes list "goes with" are picked first, so they lead the combination.
        courses.sort(key=lambda c: not any(d["goes_with"] for d in meal_dishes if d["course"] == c))
        chosen = []
        notes = {}
        # A carried dish fills its slot here: use this meal's row of the same name
        # (so its course and "goes with" apply), else treat it as the main.
        for d, from_meal in carried:
            here = next((x for x in meal_dishes if x["dish"].lower() == d["dish"].lower()), None)
            here = here or dict(d, course="main", goes_with=set())
            chosen.append(here)
            notes[id(here)] = f"from {from_meal.lower()}"
        carried = []
        filled = {c["course"] for c in chosen}
        for course in courses:
            if course in filled:
                continue
            if any(c["goes_with"] == {"none"} for c in chosen):
                break  # e.g. poha comes alone
            ok = [d for d in meal_dishes if d["course"] == course and not d["skip"]
                  and day not in d["not_on"] and (d["veg"] or not veg_only)
                  and d["dish"] not in used_today
                  and all(goes_together(c, d, meal_dishes) for c in chosen)]
            if not ok:
                continue
            fresh = [d for d in ok
                     if not last_served.get(d["dish"])
                     or (for_date - datetime.fromisoformat(last_served[d["dish"]]).date()).days >= gap]
            pool = fresh or sorted(ok, key=lambda d: last_served.get(d["dish"], ""))[:3]
            pick_one = rng.choice(pool)
            used_today.add(pick_one["dish"])
            chosen.append(pick_one)
            if pick_one["carries"] and meal != settings.get("meals", ["Dinner"])[-1]:
                carried.append((pick_one, meal))
                notes[id(pick_one)] = "2 times"
        if chosen:
            # Show dishes in the sheet's course order (e.g. base, main, side).
            sheet_order = []
            for d in meal_dishes:
                if d["course"] not in sheet_order:
                    sheet_order.append(d["course"])
            chosen.sort(key=lambda d: sheet_order.index(d["course"]) if d["course"] in sheet_order else 99)
            result.append((meal, [(d, notes.get(id(d), "")) for d in chosen]))
    return result


def build_message(menu, settings, for_date):
    lines = [settings.get("header", "Menu for {day} {date}:").format(
        date=for_date.strftime("%d/%m"), day=for_date.strftime("%A"))]
    for meal, chosen in menu:
        if len(menu) > 1:
            label = settings.get("meal_labels", {}).get(meal, f"*{meal}*")
            lines += ["", label]
        bullet = settings.get("bullet", "- ")
        for d, note in chosen:
            extra = [x for x in (d["qty"], note) if x]
            lines.append(f"{bullet}{d['dish']}" + (f" ({', '.join(extra)})" if extra else ""))
    if settings.get("footer"):
        lines += ["", settings["footer"]]
    return "\n".join(lines)


def read_sheet_tab(settings, gid, backup_name):
    """Read one tab of the Google Sheet as CSV rows; keep a backup copy."""
    url = (os.environ.get("SHEET_URL") or settings.get("sheet_url") or "").strip()
    local = os.path.join(HERE, backup_name)
    text = None
    if url:
        try:
            m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
            csv_url = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv&gid={gid}"
            with urllib.request.urlopen(csv_url, timeout=30) as r:
                fetched = r.read().decode("utf-8-sig")
            if "<html" not in fetched[:500].lower():
                text = fetched
                with open(local, "w", encoding="utf-8") as f:
                    f.write(fetched)
        except Exception as e:
            print(f"WARNING: couldn't read the sheet ({e}). Using last saved copy.")
    if text is None:
        with open(local, encoding="utf-8-sig") as f:
            text = f.read()
    return list(csv.DictReader(io.StringIO(text)))


def combos_main(settings, for_date):
    import combos as cb
    all_combos = cb.parse_combos(read_sheet_tab(settings, settings["combos_gid"], "combos.csv"))
    path = os.path.join(HERE, "history.csv")
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    breakfast, dinner = None, None
    plan_path = os.path.join(HERE, "plan.csv")
    if os.path.exists(plan_path):
        by_menu = {(c["meal"], c["menu"]): c for c in all_combos}
        with open(plan_path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["date"] == for_date.isoformat():
                    breakfast = by_menu.get(("breakfast", r["breakfast"])) or {
                        "meal": "breakfast", "menu": r["breakfast"], "rice": False, "carry": False}
                    dinner = by_menu.get(("dinner", r["dinner"])) or {
                        "meal": "dinner", "menu": r["dinner"], "rice": False, "sides_only": False}
    if not (breakfast and dinner):
        breakfast, dinner = cb.pick(all_combos, rows, for_date, settings)
    message = cb.build_message(breakfast, dinner, settings, for_date)
    with open(os.path.join(HERE, "menu.txt"), "w", encoding="utf-8") as f:
        f.write(message)
    with open(os.path.join(HERE, "menu_encoded.txt"), "w", encoding="utf-8") as f:
        f.write(urllib.parse.quote(message, safe=""))
    rows = [r for r in rows if r["date"] != for_date.isoformat()]
    rows.append({"date": for_date.isoformat(),
                 "dishes": " | ".join(c["menu"] for c in (breakfast, dinner) if c),
                 "dinner_rice": "yes" if dinner and dinner["rice"] else "no"})
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "dishes", "dinner_rice"], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows[-90:])
    print(message)


def encode_only():
    """After menu.txt is edited by hand, refresh the WhatsApp-ready copy."""
    with open(os.path.join(HERE, "menu.txt"), encoding="utf-8") as f:
        message = f.read().strip()
    with open(os.path.join(HERE, "menu_encoded.txt"), "w", encoding="utf-8") as f:
        f.write(urllib.parse.quote(message, safe=""))
    print(message)


def main():
    if "--encode-only" in sys.argv:
        return encode_only()
    settings = load_settings()
    for_date = datetime.now(IST).date()
    if settings.get("menu_for", "tomorrow") == "tomorrow":
        for_date += timedelta(days=1)
    off = [d.lower()[:3] for d in settings.get("cook_off_days", [])]
    if DAYS[for_date.weekday()] in off:
        print(f"Cook is off on {for_date:%A}. No menu today.")
        return
    if settings.get("combos_gid") is not None:
        return combos_main(settings, for_date)
    dishes = load_dishes(settings)
    if not dishes:
        raise SystemExit("No dishes found. Check the sheet or dishes.csv.")
    hist = os.path.join(HERE, "history.csv")
    if os.environ.get("FORCE") != "1" and os.path.exists(hist):
        with open(hist, encoding="utf-8") as f:
            if any(r["date"] == for_date.isoformat() for r in csv.DictReader(f)):
                print(f"Menu for {for_date} already made (maybe reviewed). Leaving it. Set FORCE=1 to redo.")
                return
    last_served = load_history(for_date)
    menu = pick(dishes, settings, last_served, for_date)
    message = build_message(menu, settings, for_date)

    with open(os.path.join(HERE, "menu.txt"), "w", encoding="utf-8") as f:
        f.write(message)
    with open(os.path.join(HERE, "menu_encoded.txt"), "w", encoding="utf-8") as f:
        f.write(urllib.parse.quote(message, safe=""))

    path = os.path.join(HERE, "history.csv")
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != for_date.isoformat()]
    rows.append({"date": for_date.isoformat(), "dishes": " | ".join(dict.fromkeys(d["dish"] for _, chosen in menu for d, _ in chosen))})
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "dishes"])
        w.writeheader()
        w.writerows(rows[-90:])
    print(message)


if __name__ == "__main__":
    main()
