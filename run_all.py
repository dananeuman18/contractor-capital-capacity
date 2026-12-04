# run_all.py
# Runs the full pipeline in order: companies -> bronze -> silver -> gold.
# Usage, from the project folder with the credit-risk environment active:
#     python run_all.py

# --- Imports ---
# subprocess: runs each script as its own program | sys: finds the current Python
# time: times each step | Path: builds file paths that work on any computer
import subprocess
import sys
import time
from pathlib import Path

# --- Pipeline steps, in run order ---
SRC = Path(__file__).parent / "src"
STEPS = [
    "01_get_companies.py",      # company list from EDGAR      -> companies
    "02_get_financials.py",     # raw SEC financial data       -> bronze_facts
    "03_clean_financials.py",   # one row per company-year     -> silver_financials
    "04_build_metrics.py",      # ratios and growth metrics    -> gold_metrics
]

# --- Run each step; stop immediately if one fails ---
for step in STEPS:
    print(f"\n=== Running {step} ===")
    start = time.time()
    subprocess.run([sys.executable, str(SRC / step)], check=True)
    print(f"Finished in {time.time() - start:.0f} seconds")

print("\nPipeline complete.")