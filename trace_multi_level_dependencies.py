
from collections import defaultdict, deque
from pathlib import Path

import pandas as pd


# ==========================================================
# ATMOGRAPH - DAY 5
# MULTI-LEVEL DEPENDENCY TRACING
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data" / "processed"
OUTPUT_DIR = DATA_DIR / "day5_dependency_analysis"

GOES_INTO_FILE = DATA_DIR / "goes_into_relationships.csv"
PROVIDES_FILE = DATA_DIR / "provides_relationships.csv"

# Prevent an unusually large number of paths from consuming
# excessive memory. The output indicates if the cap is reached.
MAX_SHORTEST_PATHS_PER_NODE = 1000


GOES_COLUMNS = {
    "input_id",
    "input_name",
    "goes_into_id",
    "goes_into_name",
}

PROVIDER_COLUMNS = {
    "provider_name",
    "provider_id",
    "provided_name",
    "provided_id",
    "share_provided",
    "year",
    "source",
}


# ==========================================================
# 1. LOAD AND VALIDATE DATA
# ==========================================================

def load_data():

    print("\nLoading AtmoGraph datasets...")

    if not GOES_INTO_FILE.exists():
        raise FileNotFoundError(GOES_INTO_FILE)

    if not PROVIDES_FILE.exists():
        raise FileNotFoundError(PROVIDES_FILE)

    goes_df = pd.read_csv(
        GOES_INTO_FILE,
        dtype=str
    ).fillna("")

    provides_df = pd.read_csv(
        PROVIDES_FILE,
        dtype=str
    ).fillna("")

    missing_goes = GOES_COLUMNS - set(goes_df.columns)
    missing_provides = PROVIDER_COLUMNS - set(
        provides_df.columns
    )

    if missing_goes:
        raise ValueError(
            f"Missing GOES_INTO columns: {sorted(missing_goes)}"
        )

    if missing_provides:
        raise ValueError(
            f"Missing PROVIDES columns: {sorted(missing_provides)}"
        )

    goes_df = goes_df[
        (goes_df["input_id"] != "")
        & (goes_df["goes_into_id"] != "")
    ].drop_duplicates(
        subset=["input_id", "goes_into_id"]
    )

    provides_df = provides_df[
        (provides_df["provider_id"] != "")
        & (provides_df["provided_id"] != "")
    ].copy()

    print(f"GOES_INTO relationships: {len(goes_df)}")
    print(f"PROVIDES relationships: {len(provides_df)}")

    return goes_df, provides_df


# ==========================================================
# 2. BUILD DIRECTED DEPENDENCY GRAPH
# ==========================================================

def build_dependency_graph(goes_df):

    adjacency = defaultdict(list)
    input_names = {}

    for _, row in goes_df.iterrows():

        source_id = row["input_id"]
        target_id = row["goes_into_id"]

        adjacency[source_id].append(target_id)

        input_names[source_id] = row["input_name"]
        input_names[target_id] = row["goes_into_name"]

    # Remove repeated neighbours and sort for reproducibility.
    for node in adjacency:
        adjacency[node] = sorted(set(adjacency[node]))

    return adjacency, input_names


# ==========================================================
# 3. SELECT DISRUPTED INPUT
# ==========================================================

def select_disrupted_input(input_names):

    print("\nAvailable input IDs:", len(input_names))

    search = input(
        "\nEnter disrupted input ID or exact input name: "
    ).strip()

    if search in input_names:
        return search

    matching_ids = [
        input_id
        for input_id, name in input_names.items()
        if name.casefold() == search.casefold()
    ]

    if len(matching_ids) == 1:
        return matching_ids[0]

    if len(matching_ids) > 1:

        print("\nMultiple inputs have that name:")

        for input_id in matching_ids:
            print(f"{input_id}: {input_names[input_id]}")

        selected = input(
            "\nEnter the required input ID: "
        ).strip()

        if selected in matching_ids:
            return selected

    raise ValueError(
        "Input not found. Enter a valid input ID or exact name."
    )


# ==========================================================
# 4. MULTI-LEVEL TRACING WITH MULTIPLE SHORTEST PATHS
# ==========================================================

def trace_dependencies(start_id, adjacency, input_names):

    """
    Breadth-first search.

    Stores:
    - Shortest dependency depth for each reachable input.
    - All shortest paths, subject to the configured path cap.
    - Whether additional shortest paths were omitted.

    Depth 1 = direct dependency.
    Depth 2+ = indirect dependency.
    """

    distances = {
        start_id: 0
    }

    shortest_paths = {
        start_id: [[start_id]]
    }

    paths_truncated = {
        start_id: False
    }

    queue = deque([start_id])

    while queue:

        current_id = queue.popleft()
        current_depth = distances[current_id]

        for next_id in adjacency.get(current_id, []):

            next_depth = current_depth + 1

            candidate_paths = [
                path + [next_id]
                for path in shortest_paths[current_id]
            ]

            # First discovery: shortest distance established.
            if next_id not in distances:

                distances[next_id] = next_depth

                shortest_paths[next_id] = (
                    candidate_paths[
                        :MAX_SHORTEST_PATHS_PER_NODE
                    ]
                )

                paths_truncated[next_id] = (
                    len(candidate_paths)
                    > MAX_SHORTEST_PATHS_PER_NODE
                    or paths_truncated[current_id]
                )

                queue.append(next_id)

            # Another route with the same shortest distance.
            elif distances[next_id] == next_depth:

                existing = shortest_paths[next_id]
                remaining = (
                    MAX_SHORTEST_PATHS_PER_NODE - len(existing)
                )

                if remaining > 0:

                    existing.extend(
                        candidate_paths[:remaining]
                    )

                if (
                    len(candidate_paths) > remaining
                    or paths_truncated[current_id]
                ):
                    paths_truncated[next_id] = True

            # Longer paths are ignored because we want
            # shortest dependency paths only.

    dependency_results = []

    path_results = []

    for affected_id, depth in distances.items():

        if affected_id == start_id:
            continue

        paths = shortest_paths[affected_id]

        dependency_results.append({

            "disrupted_input_id": start_id,

            "affected_input_id": affected_id,

            "affected_input_name": input_names.get(
                affected_id,
                "Unknown"
            ),

            "dependency_depth": depth,

            "shortest_path_count": len(paths),

            "paths_truncated": paths_truncated[affected_id],

            "dependency_path": (
                " -> ".join(paths[0])
                if paths else ""
            ),
        })

        for path_number, path in enumerate(paths, start=1):

            path_results.append({

                "disrupted_input_id": start_id,

                "affected_input_id": affected_id,

                "affected_input_name": input_names.get(
                    affected_id,
                    "Unknown"
                ),

                "dependency_depth": depth,

                "path_number": path_number,

                "dependency_path": " -> ".join(path),
            })

    dependency_results.sort(
        key=lambda row: (
            row["dependency_depth"],
            row["affected_input_id"]
        )
    )

    path_results.sort(
        key=lambda row: (
            row["dependency_depth"],
            row["affected_input_id"],
            row["path_number"]
        )
    )

    return (
        dependency_results,
        path_results,
        distances,
        paths_truncated,
    )


# ==========================================================
# 5. REACHABLE DIRECTED CYCLE DETECTION
# ==========================================================

def detect_reachable_cycles(start_id, adjacency):

    visited = set()
    active = set()
    cycles = set()

    def dfs(node, path):

        visited.add(node)
        active.add(node)

        for neighbour in adjacency.get(node, []):

            if neighbour in active:

                cycle_start = path.index(neighbour)

                cycle = path[cycle_start:] + [neighbour]

                body = cycle[:-1]

                rotations = [
                    tuple(body[index:] + body[:index])
                    for index in range(len(body))
                ]

                cycles.add(min(rotations))

            elif neighbour not in visited:

                dfs(
                    neighbour,
                    path + [neighbour]
                )

        active.remove(node)

    dfs(start_id, [start_id])

    return cycles


# ==========================================================
# 6. FIND PROVIDERS FOR REACHABLE INPUTS
# ==========================================================

def find_affected_providers(
    start_id,
    distances,
    provides_df,
    input_names,
):

    affected_ids = list(distances.keys())

    affected_df = provides_df[
        provides_df["provided_id"].isin(affected_ids)
    ].copy()

    affected_df["disrupted_input_id"] = start_id

    affected_df["affected_input_name"] = (
        affected_df["provided_id"].map(input_names)
    )

    affected_df["dependency_depth"] = (
        affected_df["provided_id"].map(distances)
    )

    columns = [
        "disrupted_input_id",
        "provided_id",
        "affected_input_name",
        "dependency_depth",
        "provider_id",
        "provider_name",
        "share_provided",
        "year",
        "source",
    ]

    return affected_df[columns]


# ==========================================================
# 7. BUILD PROVIDER COVERAGE REPORT
# ==========================================================

def build_coverage_report(
    start_id,
    distances,
    input_names,
    provider_results,
):

    rows = []

    for input_id, depth in distances.items():

        matching = provider_results[
            provider_results["provided_id"] == input_id
        ]

        provider_count = len(matching)

        unique_provider_count = (
            matching["provider_id"].nunique()
            if provider_count
            else 0
        )

        rows.append({

            "disrupted_input_id": start_id,

            "input_id": input_id,

            "input_name": input_names.get(
                input_id,
                "Unknown"
            ),

            "dependency_depth": depth,

            "provider_records": provider_count,

            "unique_providers": unique_provider_count,

            "provider_coverage": (
                "RECORDED_PROVIDER_DATA_AVAILABLE"
                if provider_count
                else "NO_MATCHING_PROVIDER_RECORD"
            ),
        })

    return pd.DataFrame(rows)


# ==========================================================
# 8. EXPORT RESULTS
# ==========================================================

def export_results(
    start_id,
    input_names,
    dependency_results,
    path_results,
    provider_results,
    coverage_df,
    cycles,
    paths_truncated,
):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    dependency_df = pd.DataFrame(
        dependency_results,
        columns=[
            "disrupted_input_id",
            "affected_input_id",
            "affected_input_name",
            "dependency_depth",
            "shortest_path_count",
            "paths_truncated",
            "dependency_path",
        ],
    )

    paths_df = pd.DataFrame(
        path_results,
        columns=[
            "disrupted_input_id",
            "affected_input_id",
            "affected_input_name",
            "dependency_depth",
            "path_number",
            "dependency_path",
        ],
    )

    dependency_df.to_csv(
        OUTPUT_DIR / "multi_level_dependencies.csv",
        index=False
    )

    paths_df.to_csv(
        OUTPUT_DIR / "multiple_shortest_paths.csv",
        index=False
    )

    provider_results.to_csv(
        OUTPUT_DIR / "affected_providers.csv",
        index=False
    )

    coverage_df.to_csv(
        OUTPUT_DIR / "affected_input_coverage.csv",
        index=False
    )

    cycle_rows = []

    for cycle in cycles:

        cycle_path = list(cycle) + [cycle[0]]

        cycle_rows.append({
            "cycle": " -> ".join(cycle_path)
        })

    pd.DataFrame(
        cycle_rows,
        columns=["cycle"]
    ).to_csv(
        OUTPUT_DIR / "dependency_cycles.csv",
        index=False
    )

    total_affected = len(dependency_results)

    direct_count = sum(
        row["dependency_depth"] == 1
        for row in dependency_results
    )

    indirect_count = sum(
        row["dependency_depth"] > 1
        for row in dependency_results
    )

    max_depth = max(
        [
            row["dependency_depth"]
            for row in dependency_results
        ],
        default=0
    )

    unique_providers = (
        provider_results["provider_id"].nunique()
        if not provider_results.empty
        else 0
    )

    summary = pd.DataFrame([{

        "disrupted_input_id": start_id,

        "disrupted_input_name": input_names.get(
            start_id,
            "Unknown"
        ),

        "total_affected_inputs": total_affected,

        "direct_dependencies": direct_count,

        "indirect_dependencies": indirect_count,

        "maximum_dependency_depth": max_depth,

        "total_shortest_paths_recorded": len(path_results),

        "affected_inputs_with_provider_records": int(
            (coverage_df["provider_records"] > 0).sum()
        ),

        "affected_inputs_without_provider_records": int(
            (coverage_df["provider_records"] == 0).sum()
        ),

        "provider_records_found": len(provider_results),

        "unique_providers_found": unique_providers,

        "reachable_cycles_detected": len(cycles),

        "inputs_with_truncated_paths": sum(
            paths_truncated.values()
        ),
    }])

    summary.to_csv(
        OUTPUT_DIR / "dependency_summary.csv",
        index=False
    )

    print("\nExport completed!")

    print(f"Output folder: {OUTPUT_DIR}")

    for filename in [
        "multi_level_dependencies.csv",
        "multiple_shortest_paths.csv",
        "affected_providers.csv",
        "affected_input_coverage.csv",
        "dependency_cycles.csv",
        "dependency_summary.csv",
    ]:
        print(f"- {filename}")

    return summary


# ==========================================================
# 9. MAIN EXECUTION
# ==========================================================

def main():

    print("=" * 60)
    print("       ATMOGRAPH - DAY 5")
    print("       MULTI-LEVEL DEPENDENCY TRACING")
    print("=" * 60)

    goes_df, provides_df = load_data()

    adjacency, input_names = build_dependency_graph(
        goes_df
    )

    print("\nDependency direction:")
    print("Source input -> Receiving input")

    start_id = select_disrupted_input(input_names)

    print(
        f"\nSelected disruption: "
        f"{input_names.get(start_id, 'Unknown')} ({start_id})"
    )

    (
        dependency_results,
        path_results,
        distances,
        paths_truncated,
    ) = trace_dependencies(
        start_id,
        adjacency,
        input_names,
    )

    cycles = detect_reachable_cycles(
        start_id,
        adjacency,
    )

    provider_results = find_affected_providers(
        start_id,
        distances,
        provides_df,
        input_names,
    )

    coverage_df = build_coverage_report(
        start_id,
        distances,
        input_names,
        provider_results,
    )

    summary = export_results(
        start_id,
        input_names,
        dependency_results,
        path_results,
        provider_results,
        coverage_df,
        cycles,
        paths_truncated,
    )

    print("\n" + "=" * 60)
    print("             ANALYSIS SUMMARY")
    print("=" * 60)

    print(summary.to_string(index=False))

    print("\nDependency levels:")

    if dependency_results:

        for row in dependency_results:

            print(
                f"Level {row['dependency_depth']}: "
                f"{row['affected_input_name']} "
                f"({row['affected_input_id']}) | "
                f"Shortest paths: {row['shortest_path_count']}"
            )

    else:
        print("No downstream dependencies found.")

    print("\nProvider coverage:")

    print(
        coverage_df[
            [
                "input_id",
                "input_name",
                "provider_records",
                "provider_coverage",
            ]
        ].to_string(index=False)
    )

    print(
        f"\nReachable cycles detected: {len(cycles)}"
    )

    print(
        "\nTotal shortest paths recorded:",
        len(path_results)
    )

    print(
        "\nInputs with truncated paths:",
        sum(paths_truncated.values())
    )

    print("\nDay 5 dependency tracing completed!")


if __name__ == "__main__":
    main()
