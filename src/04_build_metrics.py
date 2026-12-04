# 04_build_metrics.py
# Builds gold_metrics from silver_financials: liquidity, contractor-specific, leverage,
# profitability, cash quality and growth-vs-capacity metrics, one row per company-year.
#
# Decisions (made Dec 2026):
#   Dividends   Blank dividends count as $0 (most contractors retain earnings)
#   A           Ratios use ENDING balances (average balances = tuning item)
#   B           Ratios with a zero, negative or missing denominator are left blank;
#               negative equity gets its own flag (a distress signal in itself)
#   C           Revenue growth is blank when the prior fiscal year is missing
# Tuning list:  true DSCR (needs principal repayments added in script 03)

# --- Imports ---
import pandas as pd
from sqlalchemy import create_engine
from config import DB_URL

engine = create_engine(DB_URL)

# --- Load silver ---
s = pd.read_sql("SELECT * FROM silver_financials", engine).sort_values(["cik", "fiscal_year"])


# --- Helper: safe division (decision B) ---
# Returns num / den, but blank wherever den is missing, zero or negative.
# Every denominator below (revenue, equity, interest, etc.) only makes sense when positive.
def safe_div(num, den):
    return num / den.where(den > 0)


# --- Dividends: blank = $0 ---
dividends = s["dividends_paid"].fillna(0)

# --- Start the gold table with identifiers and key dollar amounts ---
# Dollar amounts kept for size comparisons; sureties look at working capital and equity directly
g = s[["cik", "company", "sic", "trade", "fiscal_year", "period_end", "revenue", "total_assets", "equity"]].copy()
g["working_capital"] = s["current_assets"] - s["current_liabilities"]
g["ebitda"] = s["operating_income"] + s["depreciation_amortization"]

# --- Liquidity: can they pay their bills? ---
g["current_ratio"] = safe_div(s["current_assets"], s["current_liabilities"])
g["wc_to_revenue"] = safe_div(g["working_capital"], s["revenue"])
g["cash_to_current_liabilities"] = safe_div(s["cash"], s["current_liabilities"])

# --- Contractor-specific ---
# Net billings: positive = overbilled (billed ahead of work, cash-favorable)
g["net_billings_to_revenue"] = safe_div(s["contract_liabilities"] - s["contract_assets"], s["revenue"])
# Days sales outstanding: average days to collect receivables
g["dso"] = safe_div(s["accounts_receivable"], s["revenue"]) * 365

# --- Leverage: how much risk are they carrying? ---
g["liabilities_to_equity"] = safe_div(s["total_liabilities"], s["equity"])
g["debt_to_equity"] = safe_div(s["long_term_debt"], s["equity"])
g["interest_coverage"] = safe_div(s["operating_income"], s["interest_expense"])

# --- Bank covenant metrics ---
g["ebitda_interest_coverage"] = safe_div(g["ebitda"], s["interest_expense"])
g["debt_to_ebitda"] = safe_div(s["long_term_debt"], g["ebitda"])

# --- Profitability ---
g["gross_margin"] = safe_div(s["gross_profit"], s["revenue"])
g["operating_margin"] = safe_div(s["operating_income"], s["revenue"])
g["net_margin"] = safe_div(s["net_income"], s["revenue"])
g["roa"] = safe_div(s["net_income"], s["total_assets"])
g["roe"] = safe_div(s["net_income"], s["equity"])

# --- Cash quality: are earnings backed by cash? ---
g["ocf_to_net_income"] = safe_div(s["operating_cash_flow"], s["net_income"])
g["ocf_to_revenue"] = safe_div(s["operating_cash_flow"], s["revenue"])

# --- Growth vs capacity (the Phase 1 headline) ---
# Revenue growth, only when the prior fiscal year exists (decision C)
prev_revenue = s.groupby("cik")["revenue"].shift(1)
prev_year = s.groupby("cik")["fiscal_year"].shift(1)
g["revenue_growth"] = (safe_div(s["revenue"] - prev_revenue, prev_revenue)
                       .where(prev_year == s["fiscal_year"] - 1))

# Retention ratio: share of earnings kept in the business (blank when net income <= 0)
g["retention"] = 1 - safe_div(dividends, s["net_income"])

# Sustainable growth rate: the fastest a company can grow without new debt or equity.
# With ENDING equity (decision A), the exact formula is ROE*b / (1 - ROE*b).
roe_b = g["roe"] * g["retention"]
g["sgr"] = safe_div(roe_b, 1 - roe_b)

# Growth gap: positive = growing faster than retained earnings can fund (outrunning capital)
g["growth_gap"] = g["revenue_growth"] - g["sgr"]

# --- Distress flag (decision B) ---
g["negative_equity"] = s["equity"] < 0

# --- Save to Postgres (gold layer) ---
g.to_sql("gold_metrics", engine, if_exists="replace", index=False)

# --- Run summary ---
print(f"Saved {len(g):,} company-years with {g.shape[1] - 5} metrics for {g['cik'].nunique()} companies")