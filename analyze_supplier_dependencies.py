
import pandas as pd
from pathlib import Path

# ==================================================
# 1. PATHS
# ==================================================

DATA_DIR = Path("data/processed")
OUTPUT_DIR = DATA_DIR / "day4_analysis"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

providers = pd.read_csv(DATA_DIR / "providers_nodes.csv")
inputs = pd.read_csv(DATA_DIR / "inputs_nodes.csv")
provides = pd.read_csv(DATA_DIR / "provides_relationships.csv")

print("\n========== ATMOGRAPH DAY 4 ==========")
print("Supplier and Input Dependency Analysis")


# ==================================================
# 2. DATA VALIDATION
# ==================================================

required_provider = {"provider_id", "provider_name", "provider_type"}
required_input = {"input_id", "input_name", "type", "stage_name", "stage_id"}
required_relationship = {
    "provider_id", "provider_name", "provided_id",
    "provided_name", "share_provided", "year", "source"
}

for name, df, required in [
    ("Providers", providers, required_provider),
    ("Inputs", inputs, required_input),
    ("PROVIDES", provides, required_relationship)
]:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{name} missing columns: {sorted(missing)}")

if providers["provider_id"].duplicated().any():
    raise ValueError("Duplicate provider IDs found.")

if inputs["input_id"].duplicated().any():
    raise ValueError("Duplicate input IDs found.")

if provides[["provider_id", "provided_id"]].isna().any().any():
    raise ValueError("Missing relationship endpoint IDs.")

if provides.duplicated(["provider_id", "provided_id", "year"]).any():
    raise ValueError("Duplicate provider-input-year relationships found.")

provider_types = providers.set_index("provider_id")["provider_type"]

unknown_providers = set(provides["provider_id"]) - set(provider_types.index)
unknown_inputs = set(provides["provided_id"]) - set(inputs["input_id"])

if unknown_providers or unknown_inputs:
    raise ValueError(
        f"Unknown provider IDs: {len(unknown_providers)}, "
        f"unknown input IDs: {len(unknown_inputs)}"
    )

provides["provider_type"] = provides["provider_id"].map(provider_types)

if provides["provider_type"].isna().any():
    raise ValueError("Some relationships have no provider type.")

print("\nData validation passed.")
print("Providers:", len(providers))
print("Inputs:", len(inputs))
print("PROVIDES relationships:", len(provides))


# ==================================================
# 3. INPUT-LEVEL DEPENDENCY ANALYSIS
# ==================================================

all_counts = (
    provides.groupby("provided_id")["provider_id"]
    .nunique()
    .rename("total_provider_entities")
)

organization_counts = (
    provides[provides["provider_type"] == "organization"]
    .groupby("provided_id")["provider_id"]
    .nunique()
    .rename("identified_organization_suppliers")
)

country_counts = (
    provides[provides["provider_type"] == "country"]
    .groupby("provided_id")["provider_id"]
    .nunique()
    .rename("country_level_records")
)

input_analysis = inputs[
    ["input_id", "input_name", "type", "stage_name", "stage_id"]
].copy()

input_analysis = input_analysis.merge(
    all_counts, left_on="input_id", right_index=True, how="left"
)

input_analysis = input_analysis.merge(
    organization_counts, left_on="input_id", right_index=True, how="left"
)

input_analysis = input_analysis.merge(
    country_counts, left_on="input_id", right_index=True, how="left"
)

count_columns = [
    "total_provider_entities",
    "identified_organization_suppliers",
    "country_level_records"
]

input_analysis[count_columns] = (
    input_analysis[count_columns].fillna(0).astype(int)
)

input_analysis["organization_supplier_category"] = (
    input_analysis["identified_organization_suppliers"].map(
        lambda n:
            "No recorded organization supplier" if n == 0
            else "One identified organization supplier" if n == 1
            else "Multiple identified organization suppliers"
    )
)


# ==================================================
# 4. ORGANIZATION SUPPLIER RANKING
# ==================================================

organization_relationships = provides[
    provides["provider_type"] == "organization"
].copy()

organization_ranking = (
    organization_relationships.groupby(["provider_id", "provider_name"])
    .agg(
        unique_inputs_supplied=("provided_id", "nunique"),
        relationship_records=("provided_id", "size"),
        years_recorded=("year", "nunique")
    )
    .reset_index()
)

organization_ranking = organization_ranking.merge(
    providers[["provider_id", "provider_type", "country"]],
    on="provider_id",
    how="left"
)

# Keep aggregate dataset categories visible, but label them.
organization_ranking["entity_class"] = (
    organization_ranking["provider_name"].str.lower().map(
        lambda name: "Aggregate category"
        if name in ["various companies", "various countries"]
        else "Named organization"
    )
)

organization_ranking = organization_ranking.sort_values(
    ["unique_inputs_supplied", "relationship_records"],
    ascending=False
).reset_index(drop=True)

organization_ranking.insert(
    0, "rank", range(1, len(organization_ranking) + 1)
)


# ==================================================
# 5. COUNTRY-LEVEL SUPPLY COVERAGE
# ==================================================

country_relationships = provides[
    provides["provider_type"] == "country"
].copy()

country_ranking = (
    country_relationships.groupby(["provider_id", "provider_name"])
    .agg(
        unique_inputs_recorded=("provided_id", "nunique"),
        relationship_records=("provided_id", "size"),
        years_recorded=("year", "nunique")
    )
    .reset_index()
    .sort_values("unique_inputs_recorded", ascending=False)
    .reset_index(drop=True)
)

country_ranking.insert(
    0, "rank", range(1, len(country_ranking) + 1)
)


# ==================================================
# 6. INPUT-LEVEL RELATIONSHIP SUMMARY
# ==================================================

relationship_summary = (
    provides.groupby(["provided_id", "provided_name"])
    .agg(
        total_provider_entities=("provider_id", "nunique"),
        organization_suppliers=(
            "provider_id",
            lambda ids: ids[
                ids.isin(
                    organization_relationships["provider_id"]
                )
            ].nunique()
        ),
        country_level_records=(
            "provider_id",
            lambda ids: ids[
                ids.isin(
                    country_relationships["provider_id"]
                )
            ].nunique()
        ),
        relationship_records=("provider_id", "size"),
        years_recorded=("year", "nunique"),
        first_recorded_year=("year", "min"),
        latest_recorded_year=("year", "max")
    )
    .reset_index()
)


# ==================================================
# 7. YEAR-WISE ORGANIZATION SUPPLIER ANALYSIS
# ==================================================

yearly_organization_analysis = (
    organization_relationships
    .groupby(["year", "provided_id", "provided_name"])
    .agg(
        identified_organization_suppliers=("provider_id", "nunique")
    )
    .reset_index()
    .sort_values(["year", "provided_name"])
)


# ==================================================
# 8. SHARE DATA QUALITY
# ==================================================

share_quality = pd.DataFrame([
    ["Total relationship records", len(provides)],
    ["Valid share values", int(provides["share_provided"].notna().sum())],
    ["Missing share values", int(provides["share_provided"].isna().sum())],
    ["Missing year values", int(provides["year"].isna().sum())],
    [
        "Organization relationship records",
        len(organization_relationships)
    ],
    [
        "Country relationship records",
        len(country_relationships)
    ]
], columns=["metric", "value"])


# ==================================================
# 9. OVERALL STATISTICS
# ==================================================

summary = pd.DataFrame([
    ["Total provider nodes", len(providers)],
    ["Organization provider nodes", int(
        (providers["provider_type"] == "organization").sum()
    )],
    ["Country provider nodes", int(
        (providers["provider_type"] == "country").sum()
    )],
    ["Total input nodes", len(inputs)],
    ["Total PROVIDES relationships", len(provides)],
    ["Organization relationship records", len(organization_relationships)],
    ["Country relationship records", len(country_relationships)],
    [
        "Inputs with no recorded organization supplier",
        int((input_analysis["identified_organization_suppliers"] == 0).sum())
    ],
    [
        "Inputs with one identified organization supplier",
        int((input_analysis["identified_organization_suppliers"] == 1).sum())
    ],
    [
        "Inputs with multiple identified organization suppliers",
        int((input_analysis["identified_organization_suppliers"] > 1).sum())
    ],
    [
        "Providers supplying at least one input",
        int(provides["provider_id"].nunique())
    ]
], columns=["metric", "value"])


# ==================================================
# 10. SAVE OUTPUT FILES
# ==================================================

all_provider_stats = (
    provides.groupby(["provider_id", "provider_name"])
    .agg(
        unique_inputs_supplied=("provided_id", "nunique"),
        relationship_records=("provided_id", "size"),
        years_recorded=("year", "nunique"),
    )
    .reset_index()
)
provider_dependency_ranking = providers[
    ["provider_id", "provider_name", "provider_type", "country"]
].merge(all_provider_stats, on=["provider_id", "provider_name"], how="left")
provider_dependency_ranking[
    ["unique_inputs_supplied", "relationship_records", "years_recorded"]
] = (
    provider_dependency_ranking[
        ["unique_inputs_supplied", "relationship_records", "years_recorded"]
    ]
    .fillna(0)
    .astype(int)
)
provider_dependency_ranking = provider_dependency_ranking.sort_values(
    ["unique_inputs_supplied", "relationship_records", "provider_id"],
    ascending=[False, False, True],
).reset_index(drop=True)
provider_dependency_ranking.insert(0, "rank", range(1, len(provider_dependency_ranking) + 1))

outputs = {
    "input_supplier_dependency.csv": input_analysis,
    "organization_supplier_ranking.csv": organization_ranking,
    "country_supply_coverage.csv": country_ranking,
    "provider_dependency_ranking.csv": provider_dependency_ranking,
    "supplier_relationship_summary.csv": relationship_summary,
    "yearly_organization_supplier_analysis.csv": yearly_organization_analysis,
    "share_data_quality.csv": share_quality,
    "day4_overall_statistics.csv": summary
}

for filename, dataframe in outputs.items():
    dataframe.to_csv(OUTPUT_DIR / filename, index=False)


# ==================================================
# 11. DISPLAY RESULTS
# ==================================================

print("\n========== OVERALL STATISTICS ==========")
print(summary.to_string(index=False))

print("\n========== TOP 10 ORGANIZATION SUPPLIERS ==========")
print(
    organization_ranking[
        ["rank", "provider_name", "entity_class", "unique_inputs_supplied"]
    ].head(10).to_string(index=False)
)

print("\n========== TOP 10 COUNTRY-LEVEL RECORDS ==========")
print(
    country_ranking.head(10).to_string(index=False)
)

print("\n========== ORGANIZATION SUPPLIER DEPENDENCY ==========")
print(
    input_analysis["organization_supplier_category"]
    .value_counts()
    .to_string()
)

print("\n========== INPUTS WITH ONE ORGANIZATION SUPPLIER ==========")
print(
    input_analysis[
        input_analysis["identified_organization_suppliers"] == 1
    ][["input_name", "identified_organization_suppliers"]]
    .to_string(index=False)
)

print("\n========== SHARE DATA QUALITY ==========")
print(share_quality.to_string(index=False))

print("\nAnalysis completed successfully.")
print("Results saved in:", OUTPUT_DIR.resolve())
