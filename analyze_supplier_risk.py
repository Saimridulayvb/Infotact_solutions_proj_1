
from pathlib import Path
import pandas as pd


# ============================================================
# ATMOGRAPH - DAY 7
# SUPPLIER RISK AND ALTERNATIVE SUPPLIER ANALYSIS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data" / "processed"
OUTPUT_DIR = DATA_DIR / "day7_supplier_risk"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 1. LOAD DATASETS
# ============================================================

def load_data():

    files = {
        "dependency": "day4_analysis/input_supplier_dependency.csv",
        "concentration": "day4_analysis/supplier_concentration_hhi.csv",
        "eligible_concentration": "day4_analysis/eligible_supplier_concentration.csv",
        "providers": "provides_relationships.csv",
        "ranking": "day4_analysis/provider_dependency_ranking.csv"
    }

    data = {}

    for key, filename in files.items():

        path = DATA_DIR / filename

        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        data[key] = pd.read_csv(path)

    print("\nAll Day 7 datasets loaded successfully.")

    return data


# ============================================================
# 2. PREPARE PROVIDER CLASSIFICATION
# ============================================================

def prepare_providers(providers, ranking):

    providers = providers.copy()
    ranking = ranking.copy()

    for column in ["provider_id", "provided_id"]:
        providers[column] = (
            providers[column].astype(str).str.strip()
        )

    ranking["provider_id"] = (
        ranking["provider_id"].astype(str).str.strip()
    )

    lookup = ranking[
        ["provider_id", "provider_type", "country"]
    ].drop_duplicates("provider_id")

    providers = providers.merge(
        lookup,
        on="provider_id",
        how="left"
    )

    def classify_entity(row):

        name = str(row["provider_name"]).strip().lower()
        provider_type = str(row["provider_type"]).strip().lower()

        # Correct aggregate classifications.

        if name == "various countries":
            return "COUNTRY_LEVEL"

        if name == "various companies":
            return "AGGREGATE_CATEGORY"

        if provider_type == "organization":
            return "NAMED_ORGANIZATION"

        if provider_type == "country":
            return "COUNTRY_LEVEL"

        return "UNCLASSIFIED"

    providers["supplier_entity_classification"] = (
        providers.apply(classify_entity, axis=1)
    )

    return providers


# ============================================================
# 3. IDENTIFY SUPPLIER DEPENDENCY CATEGORY
# ============================================================

def classify_supplier_dependency(dependency, providers):

    result = dependency.copy()

    records = []

    for _, row in result.iterrows():

        input_id = str(row["input_id"]).strip()

        matching = providers[
            providers["provided_id"] == input_id
        ]

        named = matching[
            matching["supplier_entity_classification"]
            == "NAMED_ORGANIZATION"
        ]

        aggregate = matching[
            matching["supplier_entity_classification"]
            == "AGGREGATE_CATEGORY"
        ]

        records.append({

            "input_id": input_id,

            "named_organization_supplier_count":
                named["provider_id"].nunique(),

            "aggregate_supplier_category_count":
                aggregate["provider_id"].nunique()

        })

    counts = pd.DataFrame(records)

    result = result.merge(
        counts,
        on="input_id",
        how="left"
    )

    def classify(row):

        named = row["named_organization_supplier_count"]
        aggregate = row["aggregate_supplier_category_count"]

        if named == 0 and aggregate > 0:
            return "AGGREGATE_SUPPLIER_DATA_ONLY"

        if named == 0:
            return "NO_RECORDED_NAMED_ORGANIZATION"

        if named == 1:
            return "SINGLE_NAMED_ORGANIZATION_SUPPLIER"

        return "MULTIPLE_NAMED_ORGANIZATION_SUPPLIERS"

    result["named_supplier_dependency_status"] = (
        result.apply(classify, axis=1)
    )

    return result


# ============================================================
# 4. ANALYSE ALTERNATIVE SUPPLIERS
# ============================================================

def create_alternative_supplier_report(dependency, providers):

    records = []

    for _, row in dependency.iterrows():

        input_id = str(row["input_id"]).strip()

        matching = providers[
            providers["provided_id"] == input_id
        ]

        named = matching[
            matching["supplier_entity_classification"]
            == "NAMED_ORGANIZATION"
        ]

        aggregate = matching[
            matching["supplier_entity_classification"]
            == "AGGREGATE_CATEGORY"
        ]

        unique_named = (
            named[
                ["provider_id", "provider_name", "country"]
            ]
            .drop_duplicates()
            .sort_values(["provider_name", "provider_id"])
        )

        supplier_names = unique_named["provider_name"].tolist()

        # Named organization suppliers.

        for _, supplier in unique_named.iterrows():

            other_suppliers = [
                name for name in supplier_names
                if name != supplier["provider_name"]
            ]

            records.append({

                "input_id": input_id,
                "input_name": row["input_name"],

                "provider_id": supplier["provider_id"],
                "provider_name": supplier["provider_name"],
                "country": supplier["country"],

                "supplier_entity_classification":
                    "NAMED_ORGANIZATION",

                "total_named_organization_suppliers":
                    len(supplier_names),

                "aggregate_supplier_category_count":
                    aggregate["provider_id"].nunique(),

                "other_recorded_suppliers":
                    ", ".join(other_suppliers),

                "alternative_supplier_count":
                    len(other_suppliers),

                "alternative_availability": (
                    "OTHER_RECORDED_NAMED_ORGANIZATIONS_AVAILABLE"
                    if other_suppliers
                    else "NO_OTHER_RECORDED_NAMED_ORGANIZATION"
                ),

                "substitutability_verified": "NO"

            })

        # Aggregate supplier records are kept separately.

        unique_aggregate = aggregate.drop_duplicates(
            ["provider_id", "provider_name"]
        )

        for _, supplier in unique_aggregate.iterrows():

            records.append({

                "input_id": input_id,
                "input_name": row["input_name"],

                "provider_id": supplier["provider_id"],
                "provider_name": supplier["provider_name"],
                "country": supplier["country"],

                "supplier_entity_classification":
                    "AGGREGATE_CATEGORY",

                "total_named_organization_suppliers":
                    len(supplier_names),

                "aggregate_supplier_category_count":
                    aggregate["provider_id"].nunique(),

                "other_recorded_suppliers": None,

                "alternative_supplier_count": 0,

                "alternative_availability":
                    "AGGREGATE_CATEGORY_NOT_NAMED_SUPPLIER",

                "substitutability_verified": "NO"

            })

        # Inputs without named or aggregate organization records.

        if named.empty and aggregate.empty:

            records.append({

                "input_id": input_id,
                "input_name": row["input_name"],

                "provider_id": None,
                "provider_name": None,
                "country": None,

                "supplier_entity_classification":
                    "NO_RECORDED_ORGANIZATION",

                "total_named_organization_suppliers": 0,
                "aggregate_supplier_category_count": 0,

                "other_recorded_suppliers": None,
                "alternative_supplier_count": 0,

                "alternative_availability":
                    "NO_RECORDED_ORGANIZATION_SUPPLIER",

                "substitutability_verified": "NO"

            })

    return pd.DataFrame(records)


# ============================================================
# 5. IDENTIFY AGGREGATE RECORDS IN HHI DATA
# ============================================================

def get_aggregate_input_years(providers):

    aggregate = providers[
        providers["supplier_entity_classification"]
        == "AGGREGATE_CATEGORY"
    ].copy()

    aggregate["year"] = pd.to_numeric(
        aggregate["year"],
        errors="coerce"
    )

    return (
        aggregate[
            ["provided_id", "year"]
        ]
        .drop_duplicates()
        .rename(columns={"provided_id": "input_id"})
    )


# ============================================================
# 6. ANALYSE SUPPLIER CONCENTRATION
# ============================================================

def create_concentration_analysis(
    dependency,
    eligible_concentration,
    providers
):

    result = dependency[
        [
            "input_id",
            "input_name",
            "named_organization_supplier_count",
            "aggregate_supplier_category_count"
        ]
    ].copy()

    eligible = eligible_concentration.copy()

    eligible["year"] = pd.to_numeric(
        eligible["year"],
        errors="coerce"
    )

    aggregate_years = get_aggregate_input_years(providers)

    result = result.merge(
        eligible[
            [
                "input_id",
                "year",
                "supplier_count",
                "available_share_count",
                "original_share_total",
                "hhi",
                "normalized_hhi",
                "concentration_status"
            ]
        ],
        on="input_id",
        how="left"
    )

    result = result.merge(
        aggregate_years.assign(
            aggregate_record_present=True
        ),
        on=["input_id", "year"],
        how="left"
    )

    result["aggregate_record_present"] = (
        result["aggregate_record_present"].fillna(False)
    )

    def interpret(row):

        if row["aggregate_record_present"]:
            return "NOT_INTERPRETABLE_AGGREGATE_SUPPLIER_RECORD"

        value = row["normalized_hhi"]

        if pd.isna(value):
            return "SHARE_DATA_UNAVAILABLE_OR_INELIGIBLE"

        if value >= 0.25:
            return "HIGH_CONCENTRATION"

        if value >= 0.15:
            return "MODERATE_CONCENTRATION"

        return "LOW_CONCENTRATION"

    result["concentration_interpretation"] = (
        result.apply(interpret, axis=1)
    )

    result["hhi_threshold_note"] = (
        "0.25 and 0.15 are heuristic thresholds used in this analysis"
    )

    return result


# ============================================================
# 7. CREATE SUPPLIER RISK DETAILS
# ============================================================

def create_supplier_risk_details(
    dependency,
    eligible_concentration,
    providers,
    alternative_report
):

    result = dependency.copy()

    eligible = eligible_concentration.copy()

    eligible["year"] = pd.to_numeric(
        eligible["year"],
        errors="coerce"
    )

    aggregate_years = get_aggregate_input_years(providers)

    # Exclude HHI records containing aggregate supplier
    # categories from named-company concentration assessment.

    usable = eligible.merge(
        aggregate_years.assign(
            aggregate_record_present=True
        ),
        on=["input_id", "year"],
        how="left"
    )

    usable = usable[
        usable["aggregate_record_present"].isna()
    ].copy()

    latest = (
        usable.sort_values("year")
        .drop_duplicates("input_id", keep="last")
    )

    result = result.merge(
        latest[
            [
                "input_id",
                "year",
                "hhi",
                "normalized_hhi",
                "concentration_status"
            ]
        ].rename(columns={"year": "hhi_year"}),
        on="input_id",
        how="left"
    )

    alternative_counts = (
        alternative_report[
            alternative_report["supplier_entity_classification"]
            == "NAMED_ORGANIZATION"
        ]
        .groupby("input_id")
        .agg(
            alternative_supplier_count=(
                "alternative_supplier_count",
                "max"
            )
        )
        .reset_index()
    )

    result = result.merge(
        alternative_counts,
        on="input_id",
        how="left"
    )

    result["alternative_supplier_count"] = (
        result["alternative_supplier_count"]
        .fillna(0)
        .astype(int)
    )

    def assign_risk(row):

        named = row["named_organization_supplier_count"]
        aggregate = row["aggregate_supplier_category_count"]
        hhi = row["normalized_hhi"]

        if named == 0 and aggregate > 0:
            return "AGGREGATE_SUPPLIER_DATA_ONLY"

        if named == 0:
            return "DATA_GAP"

        if named == 1:
            return "HIGH_DEPENDENCY_EXPOSURE"

        if pd.notna(hhi) and hhi >= 0.25:
            return "HIGH_CONCENTRATION"

        if pd.notna(hhi) and hhi >= 0.15:
            return "MODERATE_CONCENTRATION"

        if pd.notna(hhi):
            return "LOW_CONCENTRATION"

        return "MULTIPLE_SUPPLIERS_SHARE_DATA_UNAVAILABLE"

    result["supplier_risk_category"] = (
        result.apply(assign_risk, axis=1)
    )

    result["risk_interpretation_note"] = (
        "Structural supplier exposure; not disruption probability"
    )

    return result


# ============================================================
# 8. CREATE SINGLE NAMED SUPPLIER REPORT
# ============================================================

def create_single_supplier_report(dependency, providers):

    # Select inputs with exactly one named organization supplier.

    single = dependency[
        dependency["named_organization_supplier_count"] == 1
    ].copy()

    # Include only identifiable organization suppliers.

    named_organizations = providers[
        providers["supplier_entity_classification"]
        == "NAMED_ORGANIZATION"
    ].copy()

    report = single.merge(
        named_organizations[
            [
                "provided_id",
                "provider_id",
                "provider_name",
                "country",
                "year",
                "share_provided"
            ]
        ],
        left_on="input_id",
        right_on="provided_id",
        how="left"
    )

    return report


# ============================================================
# 9. CREATE DATA QUALITY REPORT
# ============================================================

def create_data_quality_report(dependency, providers):

    records = []

    for _, row in dependency.iterrows():

        input_id = str(row["input_id"]).strip()

        matching = providers[
            providers["provided_id"] == input_id
        ]

        named = matching[
            matching["supplier_entity_classification"]
            == "NAMED_ORGANIZATION"
        ]

        aggregate = matching[
            matching["supplier_entity_classification"]
            == "AGGREGATE_CATEGORY"
        ]

        country = matching[
            matching["supplier_entity_classification"]
            == "COUNTRY_LEVEL"
        ]

        records.append({

            "input_id": input_id,
            "input_name": row["input_name"],

            "total_provider_records": len(matching),

            "named_organization_records": len(named),
            "aggregate_supplier_records": len(aggregate),
            "country_level_records": len(country),

            "records_with_share":
                matching["share_provided"].notna().sum(),

            "records_without_share":
                matching["share_provided"].isna().sum(),

            "named_organization_data": (
                "AVAILABLE"
                if not named.empty
                else "NOT_RECORDED"
            ),

            "aggregate_supplier_data": (
                "PRESENT"
                if not aggregate.empty
                else "NOT_RECORDED"
            ),

            "share_data_quality": (
                "COMPLETE"
                if not matching.empty
                and matching["share_provided"].notna().all()
                else (
                    "PARTIAL"
                    if matching["share_provided"].notna().any()
                    else "UNAVAILABLE"
                )
            )

        })

    return pd.DataFrame(records)


# ============================================================
# 10. CREATE OVERALL SUMMARY
# ============================================================

def create_summary(dependency, concentration, risk):

    summary = pd.DataFrame([{

        "total_inputs_analysed": len(dependency),

        "single_recorded_organization_entity_inputs": (
            dependency["identified_organization_suppliers"] == 1
        ).sum(),

        "multiple_recorded_organization_entity_inputs": (
            dependency["identified_organization_suppliers"] > 1
        ).sum(),

        "inputs_without_recorded_organization_entity": (
            dependency["identified_organization_suppliers"] == 0
        ).sum(),

        "single_named_organization_supplier_inputs": (
            dependency["named_organization_supplier_count"] == 1
        ).sum(),

        "multiple_named_organization_supplier_inputs": (
            dependency["named_organization_supplier_count"] > 1
        ).sum(),

        "aggregate_only_inputs": (
            risk["supplier_risk_category"]
            == "AGGREGATE_SUPPLIER_DATA_ONLY"
        ).sum(),

        "eligible_concentration_records": (
            concentration["concentration_status"] == "Eligible"
        ).sum(),

        "high_dependency_exposure_inputs": (
            risk["supplier_risk_category"]
            == "HIGH_DEPENDENCY_EXPOSURE"
        ).sum(),

        "high_concentration_inputs": (
            risk["supplier_risk_category"]
            == "HIGH_CONCENTRATION"
        ).sum(),

        "moderate_concentration_inputs": (
            risk["supplier_risk_category"]
            == "MODERATE_CONCENTRATION"
        ).sum(),

        "low_concentration_inputs": (
            risk["supplier_risk_category"]
            == "LOW_CONCENTRATION"
        ).sum(),

        "multiple_suppliers_share_data_unavailable": (
            risk["supplier_risk_category"]
            == "MULTIPLE_SUPPLIERS_SHARE_DATA_UNAVAILABLE"
        ).sum(),

        "data_gap_inputs": (
            risk["supplier_risk_category"] == "DATA_GAP"
        ).sum()

    }])

    return summary


# ============================================================
# 11. SAVE ALL REPORTS
# ============================================================

def save_reports(reports):

    for filename, dataframe in reports.items():

        path = OUTPUT_DIR / filename

        dataframe.to_csv(
            path,
            index=False
        )

        print(f"Saved: {path}")


# ============================================================
# 12. MAIN FUNCTION
# ============================================================

def main():

    print("\n==============================================")
    print(" ATMOGRAPH - DAY 7")
    print(" SUPPLIER RISK AND ALTERNATIVE ANALYSIS")
    print("==============================================")

    data = load_data()

    providers = prepare_providers(
        data["providers"],
        data["ranking"]
    )

    dependency = classify_supplier_dependency(
        data["dependency"],
        providers
    )

    alternatives = create_alternative_supplier_report(
        dependency,
        providers
    )

    concentration = create_concentration_analysis(
        dependency,
        data["eligible_concentration"],
        providers
    )

    risk = create_supplier_risk_details(
        dependency,
        data["eligible_concentration"],
        providers,
        alternatives
    )

    single_supplier = create_single_supplier_report(
        dependency,
        providers
    )

    quality = create_data_quality_report(
        dependency,
        providers
    )

    summary = create_summary(
        dependency,
        concentration,
        risk
    )

    reports = {

        "supplier_risk_summary.csv": summary,

        "single_supplier_inputs.csv": single_supplier,

        "alternative_supplier_analysis.csv": alternatives,

        "supplier_concentration_analysis.csv": concentration,

        "supplier_risk_details.csv": risk,

        "data_quality_report.csv": quality

    }

    save_reports(reports)

    print("\n========== OVERALL SUMMARY ==========")
    print(summary.to_string(index=False))

    print("\n========== SINGLE NAMED SUPPLIER INPUTS ==========")

    print(
        single_supplier[
            [
                "input_id",
                "input_name",
                "provider_name",
                "provider_id",
                "country"
            ]
        ].to_string(index=False)
    )

    print("\n========== SUPPLIER RISK DISTRIBUTION ==========")

    print(
        risk["supplier_risk_category"]
        .value_counts()
        .to_string()
    )

    print("\n========== ALTERNATIVE SUPPLIER SAMPLE ==========")

    print(
        alternatives.head(15).to_string(index=False)
    )

    print("\nDay 7 supplier risk analysis completed!")
    print("\nResults folder:", OUTPUT_DIR)


# ============================================================
# 13. PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:
        main()

    except (ValueError, FileNotFoundError, KeyError) as error:
        print("\nERROR:", error)

    except Exception as error:
        print("\nUNEXPECTED ERROR:", error)
        raise
