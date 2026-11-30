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


def pick(dishes, settings, last_served, for_date):
    """Return [(meal, [dish, ...]), ...] for the day."""
    day = DAYS[for_date.weekday()]
    veg_only = day in [d.lower()[:3] for d in settings.get("veg_only_days", [])]
    gap = int(settings.get("no_repeat_days", 5))
    rng = random.Random(for_date.isoformat())
    used_today = set()
    result = []
    for meal in settings.get("meals", ["Dinner"]):
        meal_dishes = [d for d in dishes if not d["meals"] or meal.lower() in d["meals"]]
        courses = []
        for d in meal_dishes:
            if d["course"] not in courses:
                courses.append(d["course"])
        chosen = []
        for course in courses:
            ok = [d for d in meal_dishes if d["course"] == course and not d["skip"]
                  and day not in d["not_on"] and (d["veg"] or not veg_only)
                  and d["dish"] not in used_today]
            if not ok:
                continue
            fresh = [d for d in ok
                     if not last_served.get(d["dish"])
                     or (for_date - datetime.fromisoformat(last_served[d["dish"]]).date()).days >= gap]
            pool = fresh or sorted(ok, key=lambda d: last_served.get(d["dish"], ""))[:3]
            pick_one = rng.choice(pool)
            used_today.add(pick_one["dish"])
            chosen.append(pick_one)
        if chosen:
            result.append((meal, chosen))
    return result


def build_message(menu, settings, for_date):
    lines = [settings.get("header", "Menu for {day} {date}:").format(
        date=for_date.strftime("%d/%m"), day=for_date.strftime("%A"))]
    for meal, chosen in menu:
        if len(menu) > 1:
            lines += ["", f"*{meal}*"]
        lines += [f"- {d['dish']}" for d in chosen]
    if settings.get("footer"):
        lines += ["", settings["footer"]]
    return "\n".join(lines)


def main():
    settings = load_settings()
    for_date = datetime.now(IST).date()
    if settings.get("menu_for", "tomorrow") == "tomorrow":
        for_date += timedelta(days=1)
    off = [d.lower()[:3] for d in settings.get("cook_off_days", [])]
    if DAYS[for_date.weekday()] in off:
        print(f"Cook is off on {for_date:%A}. No menu today.")
        return
    dishes = load_dishes(settings)
    if not dishes:
        raise SystemExit("No dishes found. Check the sheet or dishes.csv.")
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
    rows.append({"date": for_date.isoformat(), "dishes": " | ".join(d["dish"] for _, chosen in menu for d in chosen)})
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "dishes"])
        w.writeheader()
        w.writerows(rows[-90:])
    print(message)


if __name__ == "__main__":
    main()
