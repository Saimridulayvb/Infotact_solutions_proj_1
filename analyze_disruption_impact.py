
from pathlib import Path
from collections import deque, defaultdict
import pandas as pd


# ============================================================
# ATMOGRAPH - DAY 6
# DISRUPTION IMPACT ANALYSIS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data" / "processed"
OUTPUT_DIR = DATA_DIR / "day6_impact_analysis"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 1. LOAD DATA
# ============================================================

def load_data():

    required_files = {
        "inputs": "inputs_nodes.csv",
        "dependencies": "goes_into_relationships.csv",
        "stages": "in_stage_relationships.csv",
        "providers": "provides_relationships.csv",
        "provider_ranking": "day4_analysis/provider_dependency_ranking.csv",
        "concentration": "day4_analysis/eligible_supplier_concentration.csv"
    }

    data = {}

    for key, filename in required_files.items():

        path = DATA_DIR / filename

        if not path.exists():
            raise FileNotFoundError(
                f"Required file not found: {path}"
            )

        data[key] = pd.read_csv(path)

    print("\nAll required datasets loaded successfully.")

    return data


# ============================================================
# 2. BUILD DEPENDENCY GRAPH
# ============================================================

def build_graph(dependencies):

    graph = defaultdict(list)

    for _, row in dependencies.iterrows():

        source = str(row["input_id"]).strip()
        target = str(row["goes_into_id"]).strip()

        if source and target:
            graph[source].append(target)

    # Remove duplicate edges while preserving order
    for source in graph:
        graph[source] = list(dict.fromkeys(graph[source]))

    return graph


# ============================================================
# 3. FIND DOWNSTREAM DEPENDENCIES USING BFS
# ============================================================

def trace_from_source(source, graph):

    distances = {source: 0}
    path_counts = {source: 1}
    paths = {source: [source]}

    queue = deque([source])

    while queue:

        current = queue.popleft()

        for neighbour in graph.get(current, []):

            new_distance = distances[current] + 1

            if neighbour not in distances:

                distances[neighbour] = new_distance

                path_counts[neighbour] = path_counts[current]

                paths[neighbour] = (
                    paths[current] + [neighbour]
                )

                queue.append(neighbour)

            elif new_distance == distances[neighbour]:

                path_counts[neighbour] += path_counts[current]

    return distances, path_counts, paths


# ============================================================
# 4. TRACE MULTIPLE STARTING INPUTS
# ============================================================

def trace_multiple_sources(source_ids, graph):

    results = {}

    for source in source_ids:

        distances, counts, paths = trace_from_source(
            source,
            graph
        )

        for input_id, depth in distances.items():

            if input_id not in results:

                results[input_id] = {

                    "dependency_depth": depth,

                    "shortest_path_count": counts[input_id],

                    "dependency_path": " -> ".join(paths[input_id]),

                    "source_inputs": [source]

                }

            else:

                existing = results[input_id]

                if depth < existing["dependency_depth"]:

                    existing["dependency_depth"] = depth

                    existing["shortest_path_count"] = counts[input_id]

                    existing["dependency_path"] = (
                        " -> ".join(paths[input_id])
                    )

                    existing["source_inputs"] = [source]

                elif depth == existing["dependency_depth"]:

                    existing["shortest_path_count"] += counts[input_id]

                    if source not in existing["source_inputs"]:
                        existing["source_inputs"].append(source)

    return results


# ============================================================
# 5. IDENTIFY DISRUPTION SCENARIO
# ============================================================

def get_scenario(data):

    print("\n========== DISRUPTION SCENARIO ==========")

    print("1. Input-level disruption")
    print("2. Provider-level disruption")

    choice = input(
        "\nSelect scenario (1 or 2): "
    ).strip()

    if choice == "1":

        input_id = input(
            "Enter input ID (example: N8): "
        ).strip().upper()

        inputs = data["inputs"]

        matching = inputs[
            inputs["input_id"].astype(str).str.strip()
            == input_id
        ]

        if matching.empty:

            raise ValueError(
                f"Input ID {input_id} not found."
            )

        input_name = matching.iloc[0]["input_name"]

        return {

            "scenario_type": "INPUT",

            "scenario_id": input_id,

            "scenario_name": input_name,

            "source_inputs": [input_id]

        }

    elif choice == "2":

        provider_id = input(
            "Enter provider ID (example: P58): "
        ).strip().upper()

        providers = data["providers"]

        matching = providers[
            providers["provider_id"].astype(str).str.strip()
            == provider_id
        ]

        if matching.empty:

            raise ValueError(
                f"No supply records found for provider {provider_id}."
            )

        source_inputs = sorted(
            matching["provided_id"]
            .dropna()
            .astype(str)
            .str.strip()
            .unique()
        )

        provider_name = matching.iloc[0]["provider_name"]

        return {

            "scenario_type": "PROVIDER",

            "scenario_id": provider_id,

            "scenario_name": provider_name,

            "source_inputs": source_inputs

        }

    else:

        raise ValueError(
            "Invalid selection. Choose 1 or 2."
        )


# ============================================================
# 6. CREATE AFFECTED INPUT REPORT
# ============================================================

def create_affected_inputs(results, inputs, scenario):

    input_lookup = (
        inputs.set_index("input_id").to_dict("index")
    )

    records = []

    for input_id, details in results.items():

        info = input_lookup.get(input_id, {})

        records.append({

            "scenario_type": scenario["scenario_type"],

            "scenario_id": scenario["scenario_id"],

            "scenario_name": scenario["scenario_name"],

            "affected_input_id": input_id,

            "affected_input_name": info.get(
                "input_name",
                "Unknown"
            ),

            "dependency_depth": details["dependency_depth"],

            "impact_category": (
                "DIRECTLY_DISRUPTED"
                if details["dependency_depth"] == 0
                else "INDIRECTLY_AFFECTED"
            ),

            "shortest_path_count": details["shortest_path_count"],

            "dependency_path": details["dependency_path"],

            "source_inputs": ", ".join(
                details["source_inputs"]
            )

        })

    return pd.DataFrame(records)


# ============================================================
# 7. CREATE AFFECTED PROVIDER REPORT
# ============================================================

def create_affected_providers(results, providers, ranking):

    affected_ids = set(results.keys())

    matching = providers[
        providers["provided_id"].astype(str).str.strip()
        .isin(affected_ids)
    ].copy()

    columns = [
        "affected_input_id",
        "affected_input_name",
        "dependency_depth",
        "provider_id",
        "provider_name",
        "provider_type",
        "country",
        "share_provided",
        "year",
        "source"
    ]

    if matching.empty:

        return pd.DataFrame(columns=columns)

    # Build provider classification lookup
    ranking = ranking.copy()

    ranking["provider_id"] = (
        ranking["provider_id"].astype(str).str.strip()
    )

    provider_type_lookup = (
        ranking.set_index("provider_id")["provider_type"].to_dict()
    )

    country_lookup = (
        ranking.set_index("provider_id")["country"].to_dict()
    )

    matching["provider_id"] = (
        matching["provider_id"].astype(str).str.strip()
    )

    matching["provider_type"] = (
        matching["provider_id"].map(provider_type_lookup)
    )

    matching["country"] = (
        matching["provider_id"].map(country_lookup)
    )

    matching["dependency_depth"] = (
        matching["provided_id"].astype(str).str.strip()
        .map(
            lambda x: results[x]["dependency_depth"]
        )
    )

    matching = matching.rename(columns={

        "provided_id": "affected_input_id",

        "provided_name": "affected_input_name"

    })

    return matching[columns].sort_values(
        ["dependency_depth", "affected_input_id", "provider_id"]
    )


# ============================================================
# 8. CREATE AFFECTED STAGE REPORT
# ============================================================

def create_affected_stages(results, stages):

    records = []

    for input_id, details in results.items():

        matching = stages[
            stages["input_id"].astype(str).str.strip()
            == input_id
        ]

        if matching.empty:

            records.append({

                "affected_input_id": input_id,

                "dependency_depth": details["dependency_depth"],

                "stage_id": None,

                "stage_name": "NO_RECORDED_STAGE"

            })

        else:

            for _, row in matching.iterrows():

                records.append({

                    "affected_input_id": input_id,

                    "dependency_depth": details["dependency_depth"],

                    "stage_id": row["stage_id"],

                    "stage_name": row["stage_name"]

                })

    detail = pd.DataFrame(records)

    if detail.empty:
        return detail

    return (
        detail.groupby(
            ["stage_id", "stage_name"],
            dropna=False
        )
        .agg(

            affected_input_count=(
                "affected_input_id",
                "nunique"
            ),

            affected_inputs=(
                "affected_input_id",
                lambda x: ", ".join(sorted(set(x)))
            ),

            maximum_dependency_depth=(
                "dependency_depth",
                "max"
            )

        )
        .reset_index()
    )


# ============================================================
# 9. CREATE SUPPLIER CONCENTRATION REPORT
# ============================================================

def create_concentration_report(results, concentration):

    affected_ids = set(results.keys())

    matching = concentration[
        concentration["input_id"].astype(str).str.strip()
        .isin(affected_ids)
    ].copy()

    if matching.empty:

        return pd.DataFrame(
            columns=list(concentration.columns)
            + ["dependency_depth"]
        )

    matching["dependency_depth"] = (
        matching["input_id"].astype(str).str.strip()
        .map(
            lambda x: results[x]["dependency_depth"]
        )
    )

    return matching.sort_values(
        ["dependency_depth", "input_id", "year"]
    )


# ============================================================
# 10. CREATE DATA COVERAGE REPORT
# ============================================================

def create_coverage_report(results, providers, ranking):

    # Use actual provider classification from Day 4 ranking
    provider_types = (
        ranking.assign(
            provider_id=ranking["provider_id"].astype(str).str.strip()
        )
        .set_index("provider_id")["provider_type"]
        .to_dict()
    )

    records = []

    for input_id, details in results.items():

        matching = providers[
            providers["provided_id"].astype(str).str.strip()
            == input_id
        ].copy()

        matching["provider_id"] = (
            matching["provider_id"].astype(str).str.strip()
        )

        matching["provider_type"] = (
            matching["provider_id"].map(provider_types)
        )

        organization_records = matching[
            matching["provider_type"].astype(str).str.lower()
            == "organization"
        ]

        country_records = matching[
            matching["provider_type"].astype(str).str.lower()
            == "country"
        ]

        unknown_records = matching[
            matching["provider_type"].isna()
        ]

        records.append({

            "affected_input_id": input_id,

            "dependency_depth": details["dependency_depth"],

            "total_provider_records": len(matching),

            "unique_provider_entities": (
                matching["provider_id"].nunique()
            ),

            "organization_provider_records": len(
                organization_records
            ),

            "country_level_records": len(
                country_records
            ),

            "unclassified_provider_records": len(
                unknown_records
            ),

            "records_with_share": (
                matching["share_provided"].notna().sum()
            ),

            "records_without_share": (
                matching["share_provided"].isna().sum()
            ),

            "provider_coverage": (
                "HAS_RECORDED_PROVIDER_DATA"
                if not matching.empty
                else "NO_MATCHING_PROVIDER_RECORD"
            )

        })

    return pd.DataFrame(records)


# ============================================================
# 11. GENERATE DISRUPTION SUMMARY
# ============================================================

def create_summary(
    scenario,
    results,
    affected_providers,
    affected_stages,
    coverage,
    concentration
):

    direct = sum(

        1 for item in results.values()

        if item["dependency_depth"] == 0

    )

    indirect = len(results) - direct

    maximum_depth = max(

        (
            item["dependency_depth"]
            for item in results.values()
        ),

        default=0

    )

    summary = pd.DataFrame([{

        "scenario_type": scenario["scenario_type"],

        "scenario_id": scenario["scenario_id"],

        "scenario_name": scenario["scenario_name"],

        "starting_input_count": len(scenario["source_inputs"]),

        "directly_disrupted_inputs": direct,

        "indirectly_affected_inputs": indirect,

        "total_affected_inputs": len(results),

        "maximum_dependency_depth": maximum_depth,

        "unique_affected_providers": (
            affected_providers["provider_id"].nunique()
            if not affected_providers.empty
            else 0
        ),

        "affected_stages": (
            affected_stages["stage_name"].nunique()
            if not affected_stages.empty
            else 0
        ),

        "inputs_with_provider_records": (
            (coverage["total_provider_records"] > 0).sum()
        ),

        "inputs_without_provider_records": (
            (coverage["total_provider_records"] == 0).sum()
        ),

        "eligible_concentration_records": len(
            concentration
        )

    }])

    return summary


# ============================================================
# 12. SAVE OUTPUTS IN SEPARATE SCENARIO FOLDERS
# ============================================================

def save_outputs(
    summary,
    affected_inputs,
    affected_providers,
    affected_stages,
    concentration,
    coverage,
    scenario
):

    scenario_folder = (
        OUTPUT_DIR
        / f"{scenario['scenario_type'].lower()}_"
          f"{scenario['scenario_id'].lower()}"
    )

    scenario_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    outputs = {

        "disruption_impact_summary.csv": summary,

        "affected_inputs.csv": affected_inputs,

        "affected_providers.csv": affected_providers,

        "affected_stages.csv": affected_stages,

        "supplier_concentration_context.csv": concentration,

        "data_coverage.csv": coverage

    }

    for filename, dataframe in outputs.items():

        path = scenario_folder / filename

        dataframe.to_csv(
            path,
            index=False
        )

        print(f"Saved: {path}")


# ============================================================
# 13. MAIN FUNCTION
# ============================================================

def main():

    print("\n==============================================")

    print(" ATMOGRAPH - DAY 6")

    print(" DISRUPTION IMPACT ANALYSIS")

    print("==============================================")

    # Load all datasets
    data = load_data()

    # Build dependency graph
    graph = build_graph(
        data["dependencies"]
    )

    # Select disruption scenario
    scenario = get_scenario(data)

    print("\n========== SCENARIO DETAILS ==========")

    print("Scenario type:", scenario["scenario_type"])

    print("Scenario ID:", scenario["scenario_id"])

    print("Scenario name:", scenario["scenario_name"])

    print("Starting inputs:", scenario["source_inputs"])

    # Trace downstream dependencies
    results = trace_multiple_sources(
        scenario["source_inputs"],
        graph
    )

    # Generate reports
    affected_inputs = create_affected_inputs(
        results,
        data["inputs"],
        scenario
    )

    affected_providers = create_affected_providers(
        results,
        data["providers"],
        data["provider_ranking"]
    )

    affected_stages = create_affected_stages(
        results,
        data["stages"]
    )

    concentration = create_concentration_report(
        results,
        data["concentration"]
    )

    coverage = create_coverage_report(
        results,
        data["providers"],
        data["provider_ranking"]
    )

    summary = create_summary(
        scenario,
        results,
        affected_providers,
        affected_stages,
        coverage,
        concentration
    )

    # Save all outputs separately for each scenario
    save_outputs(
        summary,
        affected_inputs,
        affected_providers,
        affected_stages,
        concentration,
        coverage,
        scenario
    )

    # Display summary
    print("\n========== DISRUPTION IMPACT SUMMARY ==========")

    print(
        summary.to_string(index=False)
    )

    print("\n========== AFFECTED INPUTS ==========")

    print(
        affected_inputs.to_string(index=False)
    )

    print("\n========== DATA COVERAGE ==========")

    print(
        coverage.to_string(index=False)
    )

    print("\nDay 6 disruption impact analysis completed!")

    print("\nResults folder:", OUTPUT_DIR)


# ============================================================
# 14. PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:

        main()

    except (ValueError, FileNotFoundError, KeyError) as error:

        print("\nERROR:", error)

    except Exception as error:

        print("\nUNEXPECTED ERROR:", error)

        raise
