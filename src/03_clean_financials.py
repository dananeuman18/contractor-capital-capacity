# 03_clean_financials.py
# Cleans bronze_facts into silver_financials: one row per company per fiscal year,
# with each line item as its own column. No ratios here; those go in script 04 (gold).
#
# Decisions (made Dec 2026):
#   1B  Keep each value as ORIGINALLY filed (earliest 10-K), to avoid look-ahead bias
#   2A  Keep every company-year; minimum-history filters happen later in analysis
#   3   Leave missing values blank, except gaps filled by accounting identities
#   4   Combine tag variations per line item using a priority order
#   5A  Hand-picked list of real contractors (shells and non-contractors dropped)
#   6   Fiscal year label: FYE in Jun-Dec = that year; FYE in Jan-May = prior year
#   7   Dropped solar installers and large engineering firms (Fluor, KBR, Jacobs, Foster Wheeler)

# --- Imports ---
import pandas as pd
from sqlalchemy import create_engine
from config import DB_URL

engine = create_engine(DB_URL)

# --- Companies to keep (decisions 5A and 7) ---
# Core contractors reviewed by hand from the 63 companies with 10-K data.
# To verify later: QXO Insulation (0001633931), likely an insulation installer.
KEEP = {
    "0000844789": "US Home Systems",
    "0001317577": "Pike Corp",
    "0000054441": "Furmanite",
    "0001027884": "Chicago Bridge & Iron",
    "0000888504": "Layne Christensen",
    "0001634424": "PowerComm Holdings",
    "0000042316": "Goldfield",
    "0000353020": "Aegion",
    "0001839412": "QualTek Services",
    "0001357971": "Energy Services of America",
    "0001703956": "Concrete Pumping Holdings",
    "0001883814": "Southland Holdings",
    "0001606163": "Limbach Holdings",
    "0000015615": "MasTec",
    "0001361538": "Primoris Services",
    "0001372020": "Great Lakes Dredge & Dock",
    "0000105634": "EMCOR Group",
    "0001402829": "Orion Group Holdings",
    "0000861459": "Granite Construction",
    "0000874238": "Sterling Infrastructure",
    "0000700923": "MYR Group",
    "0001050915": "Quanta Services",
    "0001035983": "Comfort Systems USA",
    "0002052568": "Legence",
    "0002079999": "Cardinal Infrastructure Group",
    "0001887944": "Shimmick",
    "0000100591": "Argan",
    "0000067215": "Dycom Industries",
    "0000866273": "Matrix Service",
    "0001048268": "IES Holdings",
    "0001718227": "Construction Partners",
}

# --- Trade label for each company (decision 8) ---
# Assigned by hand from each company's main line of work; SIC codes are too coarse
# to separate electrical from mechanical or civil work.
#   8   Trade label assigned by hand (electrical, mechanical, civil_heavy, telecom_utility, specialty)
TRADE = {
    # Electrical
    "0001050915": "electrical",       # Quanta Services
    "0000700923": "electrical",       # MYR Group
    "0001048268": "electrical",       # IES Holdings
    "0001317577": "electrical",       # Pike Corp
    "0000042316": "electrical",       # Goldfield
    "0001634424": "electrical",       # PowerComm Holdings
    # Mechanical / MEP
    "0000105634": "mechanical",       # EMCOR Group (electrical + mechanical hybrid)
    "0001035983": "mechanical",       # Comfort Systems USA
    "0001606163": "mechanical",       # Limbach Holdings
    "0002052568": "mechanical",       # Legence
    # Civil / heavy and general
    "0000861459": "civil_heavy",      # Granite Construction
    "0000874238": "civil_heavy",      # Sterling Infrastructure
    "0001883814": "civil_heavy",      # Southland Holdings
    "0001887944": "civil_heavy",      # Shimmick
    "0001718227": "civil_heavy",      # Construction Partners
    "0001372020": "civil_heavy",      # Great Lakes Dredge & Dock
    "0001402829": "civil_heavy",      # Orion Group Holdings
    "0001027884": "civil_heavy",      # Chicago Bridge & Iron
    "0000100591": "civil_heavy",      # Argan
    "0002079999": "civil_heavy",      # Cardinal Infrastructure Group
    "0000888504": "civil_heavy",      # Layne Christensen
    "0000353020": "civil_heavy",      # Aegion
    # Telecom and utility
    "0000067215": "telecom_utility",  # Dycom Industries
    "0000015615": "telecom_utility",  # MasTec
    "0001361538": "telecom_utility",  # Primoris Services
    "0001839412": "telecom_utility",  # QualTek Services
    "0001357971": "telecom_utility",  # Energy Services of America
    # Specialty and other
    "0001703956": "specialty",        # Concrete Pumping Holdings
    "0000866273": "specialty",        # Matrix Service
    "0000054441": "specialty",        # Furmanite
    "0000844789": "specialty",        # US Home Systems
}

# --- Line items and their tag variations (decision 4) ---
# Tags are listed in priority order: if a filing reports more than one, the first wins.
# Duration items cover a period (income and cash flow statements).
DURATION_ITEMS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "SalesRevenueNet", "ContractsRevenue", "SalesRevenueServicesNet"],
    "cost_of_revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfServices"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "depreciation_amortization": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "dividends_paid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
}
# Instant items are snapshots on one date (balance sheet).
INSTANT_ITEMS = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "accounts_receivable": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "contract_assets": ["ContractWithCustomerAssetNetCurrent",
                        "CostsAndEstimatedEarningsInExcessOfBillingsOnUncompletedContracts"],
    "contract_liabilities": ["ContractWithCustomerLiabilityCurrent",
                             "BillingsInExcessOfCostAndEstimatedEarningsOnUncompletedContracts"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity"],
    "long_term_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
}
ITEMS = {**DURATION_ITEMS, **INSTANT_ITEMS}

# Lookup table: each tag -> which line item it feeds, and its priority rank (0 = first choice)
tag_map = pd.DataFrame(
    [(tag, item, rank) for item, tags in ITEMS.items() for rank, tag in enumerate(tags)],
    columns=["tag", "item", "rank"],
)

# --- Load bronze: 10-K values in USD only ---
# 10-K/A amendments are excluded, consistent with keeping values as originally filed (1B)
raw = pd.read_sql("""SELECT cik, tag, "start", "end", val, filed FROM bronze_facts
                     WHERE form = '10-K' AND unit = 'USD'""", engine)

# Keep only chosen companies and mapped tags; merge attaches item name and rank
df = raw[raw["cik"].isin(KEEP)].merge(tag_map, on="tag")
for col in ["start", "end", "filed"]:
    df[col] = pd.to_datetime(df[col])

# --- Keep full-year values only ---
# Duration items must cover about 12 months (350-380 days handles 52/53-week years);
# 10-Ks sometimes also report single-quarter values, which would corrupt annual totals.
# Instant items have no start date.
is_duration = df["item"].isin(DURATION_ITEMS)
days = (df["end"] - df["start"]).dt.days
df = df[(is_duration & days.between(350, 380)) | (~is_duration & df["start"].isna())]

# --- Keep only fiscal year-end dates ---
# A company's fiscal year-ends are the end dates of its 12-month revenue or net income.
# This drops stray balance sheet dates (e.g., mid-year acquisition snapshots).
fy_ends = df.loc[df["item"].isin(["revenue", "net_income"]), ["cik", "end"]].drop_duplicates()
df = df.merge(fy_ends, on=["cik", "end"])

# --- Remove duplicates (decisions 1B and 4) ---
# For each company, line item and period: take the EARLIEST filing first (original as filed),
# then the highest-priority tag within that filing.
df = (df.sort_values(["cik", "item", "end", "filed", "rank"])
        .drop_duplicates(["cik", "item", "end"], keep="first"))

# --- Reshape long -> wide: one row per company per period end ---
wide = df.pivot(index=["cik", "end"], columns="item", values="val").reset_index()
for item in ITEMS:                      # guarantee every line item has a column
    if item not in wide.columns:
        wide[item] = pd.NA

# --- Fiscal year label (decision 6) ---
# FYE in June-December -> that calendar year; FYE in January-May -> prior year
wide["fiscal_year"] = wide["end"].dt.year - (wide["end"].dt.month <= 5).astype(int)
# If a company changed its fiscal year-end, two periods can share a label; keep the later one
wide = (wide.sort_values(["cik", "end"])
            .drop_duplicates(["cik", "fiscal_year"], keep="last"))

# --- Fill gaps from accounting identities (decision 3B) ---
# Flag columns record which values were derived rather than reported.
# Liabilities = Assets - Equity (approximate when a company has noncontrolling interests)
wide["liabilities_derived"] = (wide["total_liabilities"].isna()
                               & wide["total_assets"].notna() & wide["equity"].notna())
wide.loc[wide["liabilities_derived"], "total_liabilities"] = wide["total_assets"] - wide["equity"]

# Gross profit = Revenue - Cost of revenue
wide["gross_profit_derived"] = (wide["gross_profit"].isna()
                                & wide["revenue"].notna() & wide["cost_of_revenue"].notna())
wide.loc[wide["gross_profit_derived"], "gross_profit"] = wide["revenue"] - wide["cost_of_revenue"]

# Cost of revenue = Revenue - Gross profit
wide["cost_derived"] = (wide["cost_of_revenue"].isna()
                        & wide["revenue"].notna() & wide["gross_profit"].notna())
wide.loc[wide["cost_derived"], "cost_of_revenue"] = wide["revenue"] - wide["gross_profit"]

# --- Add company name and SIC code ---
sic = pd.read_sql("SELECT cik, sic FROM companies", engine)
wide = wide.merge(sic, on="cik", how="left")
wide["company"] = wide["cik"].map(KEEP)
wide = wide.rename(columns={"end": "period_end"})
wide["trade"] = wide["cik"].map(TRADE)

# --- Final column order ---
id_cols = ["cik", "company", "sic", "trade", "fiscal_year", "period_end"]
flag_cols = ["liabilities_derived", "gross_profit_derived", "cost_derived"]
silver = wide[id_cols + list(ITEMS) + flag_cols].sort_values(["cik", "fiscal_year"])

# --- Save to Postgres (silver layer) ---
silver.to_sql("silver_financials", engine, if_exists="replace", index=False)

# --- Run summary ---
print(f"Saved {len(silver):,} company-years for {silver['cik'].nunique()} companies, "
      f"fiscal years {silver['fiscal_year'].min()}-{silver['fiscal_year'].max()}")