# USITC DataWeb Tariff Extraction (Microwave BOM)

This mini project provides a Python client and scripts to pull tariff data from the USITC DataWeb API for a set of HTS codes and countries, and shape it into a weekly time series suitable for tracking changes.

## Prerequisites
- Python 3.10+
- A valid DataWeb account and API token (from the DataWeb UI: API tab → Generate Token)

## Install
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configure
Create a `.env`-style shell export (or pass via CLI):
```bash
export DATAWEB_TOKEN="<YOUR_TOKEN>"
```
Optionally override the API base URL:
```bash
export DATAWEB_BASE_URL="https://datawebws.usitc.gov/dataweb"
```

## What this contains
- `dataweb_client.py` — small client wrapper for authentication and endpoints used.
- `queries.py` — helpers to build a basic report2 query and current-tariff GETs.
- `run_tariffs.py` — pulls tariff details for the microwave HTS list and countries, saves JSON and a weekly dataset.

## Usage
Run a basic current-tariff snapshot for the curated HTS list and countries:
```bash
python run_tariffs.py --mode current --out out/current
```

Build a weekly time series from effective-date histories (if returned by the API):
```bash
python run_tariffs.py --mode weekly --start 2024-01-01 --out out/weekly
```

Arguments:
- `--mode` current|weekly
- `--start` YYYY-MM-DD start date (weekly mode)
- `--countries` comma-separated ISO numeric codes (default: 840,156,484,764,158,458,704,356)
- `--hts` comma-separated 6–10 digit HTS codes (defaults to the microwave BOM list in the script)
- `--out` output directory for JSON and CSV

## Notes
- The script uses only endpoints available in the public Swagger of DataWeb Tariff and Report services. You must supply your token via the Authorization: Bearer header.
- If DataWeb is in data-load mode, the API will return an error and the script will back off and retry.
- Weekly shaping is performed by forward-filling rate changes across weeks between effective dates. 