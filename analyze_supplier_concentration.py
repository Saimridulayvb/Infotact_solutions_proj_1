
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/processed")
OUTPUT_DIR = DATA_DIR / "day4_analysis"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Load data
providers = pd.read_csv(DATA_DIR / "providers_nodes.csv")
relationships = pd.read_csv(
    DATA_DIR / "provides_relationships.csv"
)

# Identify organization-level records only
relationships = relationships.merge(
    providers[["provider_id", "provider_type"]],
    on="provider_id",
    how="left"
)

organization_data = relationships[
    relationships["provider_type"] == "organization"
].copy()

results = []

# Calculate concentration separately for every input and year
for (input_id, input_name, year), group in organization_data.groupby(
    ["provided_id", "provided_name", "year"]
):

    shares = group["share_provided"].dropna()

    total_share = shares.sum()
    supplier_count = group["provider_id"].nunique()
    available_share_count = len(shares)

    # Default result
    hhi = None
    normalized_hhi = None
    concentration_status = "Not eligible"

    # Require all supplier records to have shares
    all_shares_available = (
        available_share_count == supplier_count
    )

    # Only calculate when share total is sufficiently complete
    if (
        all_shares_available
        and supplier_count > 0
        and 95 <= total_share <= 105
    ):

        normalized_shares = shares / total_share * 100

        hhi = (normalized_shares ** 2).sum()

        normalized_hhi = hhi / 10000

        concentration_status = "Eligible"

    results.append({
        "input_id": input_id,
        "input_name": input_name,
        "year": year,
        "supplier_count": supplier_count,
        "available_share_count": available_share_count,
        "original_share_total": round(total_share, 3),
        "hhi": round(hhi, 2) if hhi is not None else None,
        "normalized_hhi": (
            round(normalized_hhi, 4)
            if normalized_hhi is not None else None
        ),
        "concentration_status": concentration_status
    })

# Create result dataframe
hhi_results = pd.DataFrame(results)

# Sort eligible groups by concentration
eligible_results = hhi_results[
    hhi_results["concentration_status"] == "Eligible"
].copy()

eligible_results = eligible_results.sort_values(
    "hhi",
    ascending=False
)

# Save all results
hhi_results.to_csv(
    OUTPUT_DIR / "supplier_concentration_hhi.csv",
    index=False
)

eligible_results.to_csv(
    OUTPUT_DIR / "eligible_supplier_concentration.csv",
    index=False
)

# Display summary
print("\n========== SUPPLIER CONCENTRATION ANALYSIS ==========")

print("Total input-year groups:", len(hhi_results))

print(
    "Eligible groups:",
    len(eligible_results)
)

print(
    "Excluded groups:",
    len(hhi_results) - len(eligible_results)
)

print("\n========== TOP 10 CONCENTRATED INPUTS ==========")

print(
    eligible_results[
        [
            "input_name",
            "year",
            "supplier_count",
            "original_share_total",
            "hhi"
        ]
    ].head(10).to_string(index=False)
)

print("\n========== LOWEST 10 CONCENTRATED INPUTS ==========")

print(
    eligible_results[
        [
            "input_name",
            "year",
            "supplier_count",
            "hhi"
        ]
    ].tail(10).to_string(index=False)
)

print("\n========== EXCLUSION SUMMARY ==========")

print(
    hhi_results["concentration_status"]
    .value_counts()
    .to_string()
)

print("\nAnalysis completed.")
print("Output directory:", OUTPUT_DIR.resolve())

