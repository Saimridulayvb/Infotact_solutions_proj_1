
import pandas as pd
import networkx as nx
import pickle
from pathlib import Path


DATA_DIR = Path("data/processed")


def load_csv(filename):
    file_path = DATA_DIR / filename

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    return pd.read_csv(file_path)


def clean_properties(row):
    properties = {}

    for key, value in row.items():
        if pd.isna(value):
            properties[key] = None
        elif hasattr(value, "item"):
            properties[key] = value.item()
        else:
            properties[key] = value

    return properties


def build_graph():

    graph = nx.MultiDiGraph(name="AtmoGraph")

    providers = load_csv("providers_nodes.csv")
    inputs = load_csv("inputs_nodes.csv")
    stages = load_csv("stages_nodes.csv")

    provides = load_csv("provides_relationships.csv")
    goes_into = load_csv("goes_into_relationships.csv")
    is_type_of = load_csv("is_type_of_relationships.csv")
    in_stage = load_csv("in_stage_relationships.csv")

    # Provider nodes
    for _, row in providers.iterrows():
        properties = clean_properties(row)
        provider_id = str(row["provider_id"])
        provider_type = str(row["provider_type"]).lower()

        properties["node_type"] = "Provider"

        if provider_type == "organization":
            properties["additional_label"] = "Organization"
        elif provider_type == "country":
            properties["additional_label"] = "Country"

        graph.add_node(f"Provider:{provider_id}", **properties)

    # SupplyChainInput nodes
    for _, row in inputs.iterrows():
        properties = clean_properties(row)
        input_id = str(row["input_id"])
        properties["node_type"] = "SupplyChainInput"

        graph.add_node(f"SupplyChainInput:{input_id}", **properties)

    # Stage nodes
    for _, row in stages.iterrows():
        properties = clean_properties(row)
        stage_id = str(row["stage_id"])
        properties["node_type"] = "Stage"

        graph.add_node(f"Stage:{stage_id}", **properties)

    # PROVIDES relationships
    for _, row in provides.iterrows():
        properties = clean_properties(row)

        provider_id = str(row["provider_id"])
        input_id = str(row["provided_id"])

        properties["relationship_type"] = "PROVIDES"

        graph.add_edge(
            f"Provider:{provider_id}",
            f"SupplyChainInput:{input_id}",
            **properties
        )

    # GOES_INTO relationships
    for _, row in goes_into.iterrows():
        properties = clean_properties(row)

        source_id = str(row["input_id"])
        target_id = str(row["goes_into_id"])

        properties["relationship_type"] = "GOES_INTO"

        graph.add_edge(
            f"SupplyChainInput:{source_id}",
            f"SupplyChainInput:{target_id}",
            **properties
        )

    # IS_TYPE_OF relationships
    for _, row in is_type_of.iterrows():
        properties = clean_properties(row)

        source_id = str(row["input_id"])
        target_id = str(row["is_type_of_id"])

        properties["relationship_type"] = "IS_TYPE_OF"

        graph.add_edge(
            f"SupplyChainInput:{source_id}",
            f"SupplyChainInput:{target_id}",
            **properties
        )

    # IN_STAGE relationships
    for _, row in in_stage.iterrows():
        properties = clean_properties(row)

        input_id = str(row["input_id"])
        stage_id = str(row["stage_id"])

        properties["relationship_type"] = "IN_STAGE"

        graph.add_edge(
            f"SupplyChainInput:{input_id}",
            f"Stage:{stage_id}",
            **properties
        )

    return graph


def display_graph_summary(graph):

    print("\n========== ATMOGRAPH NETWORKX SUMMARY ==========")

    print(f"Total nodes: {graph.number_of_nodes()}")
    print(f"Total relationships: {graph.number_of_edges()}")

    print("\nNODE DISTRIBUTION")

    node_counts = {}

    for _, data in graph.nodes(data=True):
        node_type = data["node_type"]
        node_counts[node_type] = node_counts.get(node_type, 0) + 1

    for node_type, count in node_counts.items():
        print(f"{node_type}: {count}")

    print("\nRELATIONSHIP DISTRIBUTION")

    relationship_counts = {}

    for _, _, data in graph.edges(data=True):
        relationship_type = data["relationship_type"]
        relationship_counts[relationship_type] = (
            relationship_counts.get(relationship_type, 0) + 1
        )

    for relationship_type, count in relationship_counts.items():
        print(f"{relationship_type}: {count}")


def validate_graph(graph):

    print("\n========== GRAPH VALIDATION ==========")

    relationship_types = {
        data["relationship_type"]
        for _, _, data in graph.edges(data=True)
    }

    expected_relationship_types = {
        "PROVIDES",
        "GOES_INTO",
        "IS_TYPE_OF",
        "IN_STAGE"
    }

    provides_edges = [
        data
        for _, _, data in graph.edges(data=True)
        if data["relationship_type"] == "PROVIDES"
    ]

    checks = {
        "Expected node count (525)": graph.number_of_nodes() == 525,
        "Expected relationship count (1429)": graph.number_of_edges() == 1429,
        "Directed graph": graph.is_directed(),
        "Multigraph": graph.is_multigraph(),

        "All nodes have node_type": all(
            "node_type" in data
            for _, data in graph.nodes(data=True)
        ),

        "All edges have relationship_type": all(
            "relationship_type" in data
            for _, _, data in graph.edges(data=True)
        ),

        "All four relationship types exist":
            relationship_types == expected_relationship_types,

        "All PROVIDES edges have required properties": all(
            all(
                key in data
                for key in ["year", "share_provided", "source"]
            )
            for data in provides_edges
        ),

        "All relationship endpoints exist": all(
            source in graph and target in graph
            for source, target in graph.edges()
        )
    }

    for check, passed in checks.items():
        status = "PASS" if passed else "FAIL"
        print(f"{check}: {status}")

    passed_count = sum(checks.values())

    print(f"\nChecks passed: {passed_count}/{len(checks)}")

    if passed_count != len(checks):
        raise ValueError("Graph validation failed!")

    print("Graph validation completed successfully.")


def save_graph(graph):

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    graph_path = DATA_DIR / "atmograph_network.pkl"

    with open(graph_path, "wb") as file:
        pickle.dump(graph, file)

    print(f"\nGraph saved successfully: {graph_path}")


if __name__ == "__main__":

    graph = build_graph()

    display_graph_summary(graph)

    validate_graph(graph)

    save_graph(graph)

    print("\nAtmoGraph network construction completed successfully.")
