"""Source cards for the sixth observation edition, Balances."""

import civic
from currents_books import FLAGS

EUROSTAT_UPDATES = {"gov_10dd_edpt1": "2026-10-21", "gov_10a_taxag": "2026-11-05"}
TAX_AND_CONTRIBUTIONS = "D2_D5_D91_D61_M_D611V_D612_M_M_D613V_D614_M_D995"
ECB_DATA = "https://data.ecb.europa.eu/data/datasets/EXR"
ECB_POLICY = (
    "https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/"
    "html/usage_policy.en.html"
)


def eurostat(code, detail):
    updated = EUROSTAT_UPDATES[code]
    return (
        "Signal",
        f"{civic.CREDIT} / {code}, updated {updated}, accessed 2026-12-31. "
        "Eurostat bears no responsibility for these adaptations.",
        "Selected annual general government (S13) series for 1995-2025 in % GDP "
        "(PC_GDP). EU denotes EU27_2020. " + detail + " " + FLAGS,
        civic.WEB + code + "/default/table?lang=en",
        "https://ec.europa.eu/eurostat/help/copyright-notice",
    )


BALANCES = {
    "fiscal_balance": eurostat(
        "gov_10dd_edpt1",
        "Net lending (+) or borrowing (-) is an annual flow (B9). Consolidated "
        "gross debt is a year-end stock (GD). Each uses its own scale.",
    ),
    "tax_receipts": eurostat(
        "gov_10a_taxag",
        "Total tax receipts (D2_D5_D91) overlap with taxes plus compulsory social "
        f"contributions net of uncollectible amounts ({TAX_AND_CONTRIBUTIONS}). "
        "Production and import taxes (D2), current income and wealth taxes etc. (D5) "
        "and capital taxes (D91) share the same GDP scale as the totals.",
    ),
    "treasury_debt": (
        "Signal",
        "US Treasury / Bureau of the Fiscal Service, Debt to the Penny, accessed 2026-12-31.",
        "Stocks on the last reported day of each calendar month, 2000-01 to 2025-12, "
        "on a shared scale in nominal USD billions. Missing public and intragovernmental "
        "holdings remain gaps. Each amount comes from the same daily report.",
        "https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/debt-to-the-penny",
        "https://fiscaldata.treasury.gov/api-documentation/",
    ),
    "euro_exchange": (
        "Signal",
        "Source: ECB statistics",
        "Published monthly averages, 1999-01 to 2025-12, accessed 2026-12-31. "
        "Nominal and CPI-deflated real EER-40 indices share the 1999 Q1=100 scale. "
        "Bilateral rates give units of the selected currency per euro. "
        "A lowercase p marks provisional observations (P).",
        ECB_DATA,
        ECB_POLICY,
    ),
}
