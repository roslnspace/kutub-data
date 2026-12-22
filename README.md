# kutub-data

Place data for Kutub, an app for finding libraries and bookstores.

**Status:** Malaysia test only.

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
    python -m kutub_data.collect MY     # downloads slowly; run again to continue after a stop
    python -m kutub_data.build MY       # cleans, removes duplicates, writes data/v1 and reports/

`kutub_data/tags.py` holds the list of OpenStreetMap tags. A missing detail is left out, never guessed.
Names of OpenStreetMap editors are not kept.
