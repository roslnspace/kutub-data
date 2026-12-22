# kutub-data

Place data for Kutub, an app for finding libraries and bookstores.

Libraries and bookstores of the world, one small file for each country. `reports/world.md` shows what is in them.
**Israel is not listed**, by choice of the owner of Kutub. East Jerusalem is listed under Palestine and the Golan
Heights under Syria, as the United Nations sees them. Their outlines (`kutub_data/occupied.json`) are from Natural Earth.
Israeli-run places and places in Israeli settlements there are left out too: see `kutub_data/settlements.py`.

## Monthly update
The **Update the world** action runs by itself on the 5th of every month. To run it now: **Actions**,
**Update the world**, **Run workflow**. It takes about an hour.

If a country suddenly loses 30% or more of its places, the older file stays and `reports/world.md` says so. That is
usually a mistake in the map. If you checked it and it is right, run the action again and tick **Accept**.

## Licence
Files in `data/` contain information from OpenStreetMap, © OpenStreetMap contributors, available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
You may use and share them if you give the same credit and keep adapted databases under the ODbL.

Community places (`community/places.jsonl`) are kept apart from the OpenStreetMap files. They are checked against
OpenStreetMap for duplicates, so they are published under the ODbL too.

## Review a place someone sent in
1. Look at the proof in the form. Check the rules: no private homes without consent, no personal phone numbers,
   no sellers of pirated books.
2. Copy the `data` line, from `{` to `}`.
3. Open **Actions**, **Review a place**, **Run workflow**. Paste the line and press the green button.
4. Open the finished run to read the result. If it says the place may already be listed, compare them first.

For "Still here" or "Closed or moved", paste the place ID instead. **Everything pasted here is public.**

## Run it

    pip install -r requirements.txt pytest
    python -m pytest
    python -m kutub_data.planet    # reads the official world file from Amazon Open Data; run again to continue
    python -m kutub_data.world     # sorts by country, cleans, removes duplicates, writes data/v1 and reports/

`kutub_data/tags.py` holds the list of OpenStreetMap tags. A missing detail is left out, never guessed.
Names of OpenStreetMap editors are not kept. `kutub_data/borders.json.gz` holds simplified country borders from
OpenStreetMap; renew it with `python -m kutub_data.planet --borders`.
