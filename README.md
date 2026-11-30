# Cook menu

Every evening (about 7:45 PM India time) GitHub runs `pick_menu.py`, which
picks the next day's menu from the dish list and saves it in `menu.txt` and
`menu_encoded.txt`. The MacroDroid app on Saba's phone reads
`menu_encoded.txt` at 9 PM and sends it to the cook on WhatsApp.

- **Combos (main way):** the sheet's "Combos" tab lists whole breakfasts and dinners already sent to Akka. Each evening one breakfast and one dinner are picked (rules in `combos.py`: no rice for both meals, no rice breakfast after a rice dinner, no rice dinners back to back, "sambar for dinner" breakfasts get a "sides only" dinner, no repeat within `no_repeat_days`, no dish in both meals). Add a row to add a combo, put yes in `skip` to pause one.
- **Change dishes (old dish-by-dish mode, used only if `combos_gid` is removed from settings):** edit the Google Sheet "Cook menu - dishes" (`dishes.csv` is a backup copy the job saves each night).
  Columns: `dish`, `meal` (Breakfast, Lunch, Dinner; several allowed; blank = any), `course` (any word, e.g. base / main / side: one dish is
  picked per course), `veg` (yes/no), `not on` (days, e.g. `Tue, Sat`),
  `skip` (yes = leave it out for now), `goes with` (dishes this one pairs with, comma-separated; only those are picked for that course; `none` = served alone), `quantity` (e.g. 8, shown as "Dosa (8)"), `carries to dinner` (yes = cooked once for breakfast and dinner; dinner gets it in place of a fresh dish of that course).
- **Change the wording or rules:** edit `settings.json`
  (`meals`, `menu_for` (today or tomorrow), `header`, `footer`, `no_repeat_days`, `veg_only_days` such as `["Tue"]`, `cook_off_days` such as `["Sun"]`).
- **Run it now:** Actions tab, "Nightly menu", "Run workflow" (tick "redo" to replace a menu already made).
- **Edit tonight's menu by hand:** change `menu.txt`, then run `python pick_menu.py --encode-only` and commit both files.
