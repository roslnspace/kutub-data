# kutub-data

Place data for Kutub, an app for finding libraries and bookstores.

**Status:** Malaysia test only.

## Licence
Files in `data/` contain information from OpenStreetMap, © OpenStreetMap contributors, available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
You may use and share them if you give the same credit and keep adapted databases under the ODbL.

## Run it

    pip install -r requirements.txt pytest
    python -m pytest
    python -m kutub_data.collect MY     # downloads slowly; run again to continue after a stop
    python -m kutub_data.build MY       # cleans, removes duplicates, writes data/v1 and reports/

`kutub_data/tags.py` holds the list of OpenStreetMap tags. A missing detail is left out, never guessed.
Names of OpenStreetMap editors are not kept.
