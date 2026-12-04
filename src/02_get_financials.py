# 02_get_financials.py
# Pulls each company's financial data from the SEC (XBRL companyfacts API)
# and saves the raw values to the bronze_facts table in Postgres.

# --- Imports ---
# time: pause between requests | requests: call the SEC | pandas: tables
# sqlalchemy: connect to Postgres | config: private SEC ID and database URL
import time
import requests
import pandas as pd
from sqlalchemy import create_engine
from config import SEC_USER_AGENT, DB_URL

# --- Setup ---
# HEADERS is the ID badge the SEC requires on every request
# engine is the connection to the credit_risk database
HEADERS = {"User-Agent": SEC_USER_AGENT}
engine = create_engine(DB_URL)

# --- Company list ---
# Read the companies saved by script 01, keeping only those that filed a 10-K
companies = pd.read_sql("SELECT cik, company, sic FROM companies WHERE n_10k > 0", engine)


# --- Function: pull and flatten one company ---
# Calls the companyfacts API for one CIK and turns the nested JSON
# (line item -> unit -> list of values) into flat rows, one per reported value.
# Returns an empty list if the SEC has no financial data for the company.
def get_facts(cik):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    response = requests.get(url, headers=HEADERS, timeout=30)

    # 200 = success; anything else means no data for this company
    if response.status_code != 200:
        return []

    # Keep only us-gaap line items; .get() returns {} if a layer is missing
    us_gaap = response.json().get("facts", {}).get("us-gaap", {})

    # Three loops, one per layer: line item (tag), unit, individual value (r)
    rows = []
    for tag, info in us_gaap.items():
        for unit, records in info["units"].items():
            for r in records:
                rows.append({
                    "cik": cik,
                    "tag": tag,                  # line item name, e.g. AssetsCurrent
                    "unit": unit,                # USD, shares, etc.
                    "start": r.get("start"),     # period start (income items only)
                    "end": r["end"],             # date the value is as of
                    "val": r["val"],             # the reported number
                    "fy": r.get("fy"),           # fiscal year of the FILING, not the value
                    "fp": r.get("fp"),           # filing period: Q1, Q2, Q3, FY
                    "form": r.get("form"),       # 10-K, 10-Q, etc.
                    "filed": r.get("filed"),     # date the filing was submitted
                })
    return rows


# --- Loop through all companies ---
# Collect every company's rows into one list; track companies with no data
# sleep(0.15) keeps us under the SEC limit of 10 requests per second
all_rows = []
missing = []
for cik in companies["cik"]:
    rows = get_facts(cik)
    if rows:
        all_rows.extend(rows)
    else:
        missing.append(cik)
    time.sleep(0.15)

# --- Save to Postgres (bronze layer) ---
# Raw data, duplicates and all; cleaning happens in script 03
# if_exists="replace" rebuilds the table each run instead of duplicating it
bronze = pd.DataFrame(all_rows)
bronze.to_sql("bronze_facts", engine, if_exists="replace", index=False, chunksize=10_000)

# --- Run summary ---
print(f"Saved {len(bronze):,} rows for {bronze['cik'].nunique()} companies; {len(missing)} had no data")

import sys
sys.path.insert(0, "src")
import pandas as pd
from sqlalchemy import create_engine
from config import DB_URL
engine = create_engine(DB_URL)

HEADERS = {"User-Agent": SEC_USER_AGENT}
engine = create_engine(DB_URL)

pd.read_sql("""
    SELECT cik, company, sic
    FROM companies
    WHERE n_10k > 0
      AND cik NOT IN (SELECT DISTINCT cik FROM bronze_facts)
""", engine)
pd.set_option("display.max_rows", 100)