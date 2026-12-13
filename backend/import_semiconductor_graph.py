
"""
AtmoGraph - Semiconductor Supply Chain Graph Import
Imports processed CSV data into a separate Neo4j database.

The script:
1. Connects to atmograph-semiconductor.
2. Checks that the database is empty.
3. Creates uniqueness constraints.
4. Imports Provider, SupplyChainInput and Stage nodes.
5. Imports four relationship types.
6. Verifies imported counts.

Run from the project root:
python backend/import_semiconductor_graph.py
"""

from pathlib import Path
import os
import math

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase


# --------------------------------------------------
# 1. PROJECT PATHS AND DATABASE CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "processed"

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / "backend" / ".env")

DATABASE_NAME = os.getenv("NEO4J_DATABASE", "atmograph-semiconductor")

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")


# --------------------------------------------------
# 2. CSV FILES
# --------------------------------------------------

CSV_FILES = {
    "providers": DATA_DIR / "providers_nodes.csv",
    "inputs": DATA_DIR / "inputs_nodes.csv",
    "stages": DATA_DIR / "stages_nodes.csv",
    "provides": DATA_DIR / "provides_relationships.csv",
    "goes_into": DATA_DIR / "goes_into_relationships.csv",
    "is_type_of": DATA_DIR / "is_type_of_relationships.csv",
    "in_stage": DATA_DIR / "in_stage_relationships.csv",
}


# --------------------------------------------------
# 3. HELPER FUNCTIONS
# --------------------------------------------------

def load_csv(file_path):
    """Read a CSV and convert missing values to None."""

    if not file_path.exists():
        raise FileNotFoundError(f"CSV file not found: {file_path}")

    df = pd.read_csv(file_path)

    # Convert pandas missing values to Python None.
    df = df.astype(object).where(pd.notna(df), None)

    records = []

    for record in df.to_dict(orient="records"):
        clean_record = {}

        for key, value in record.items():
            if value is None:
                clean_record[key] = None
            elif isinstance(value, float) and math.isnan(value):
                clean_record[key] = None
            elif hasattr(value, "item"):
                clean_record[key] = value.item()
            else:
                clean_record[key] = value

        records.append(clean_record)

    return records


def check_required_columns(records, required_columns, file_name):
    """Check that required columns exist."""

    if not records:
        raise ValueError(f"{file_name} contains no records.")

    missing = set(required_columns) - set(records[0].keys())

    if missing:
        raise ValueError(
            f"{file_name} is missing columns: {sorted(missing)}"
        )


def import_in_batches(session, query, records, batch_size=500):
    """Execute a Cypher query in manageable batches."""

    total = 0

    for start in range(0, len(records), batch_size):
        batch = records[start:start + batch_size]

        result = session.run(query, rows=batch)
        summary = result.consume()

        # Return count from the query's update statistics.
        total += summary.counters.nodes_created
        total += summary.counters.relationships_created

    return total


# --------------------------------------------------
# 4. DATABASE SAFETY CHECK
# --------------------------------------------------

def check_database_is_empty(session):

    result = session.run("""
        MATCH (n)
        RETURN count(n) AS node_count
    """)

    node_count = result.single()["node_count"]

    result = session.run("""
        MATCH ()-[r]->()
        RETURN count(r) AS relationship_count
    """)

    relationship_count = result.single()["relationship_count"]

    if node_count > 0 or relationship_count > 0:
        raise RuntimeError(
            f"Database '{DATABASE_NAME}' is not empty. "
            f"Found {node_count} nodes and "
            f"{relationship_count} relationships. "
            "Import stopped to prevent duplicate data."
        )

    print("Database safety check passed: database is empty.")


# --------------------------------------------------
# 5. CREATE UNIQUENESS CONSTRAINTS
# --------------------------------------------------

def create_constraints(session):

    constraints = [
        """
        CREATE CONSTRAINT provider_id_unique IF NOT EXISTS
        FOR (p:Provider)
        REQUIRE p.provider_id IS UNIQUE
        """,
        """
        CREATE CONSTRAINT input_id_unique IF NOT EXISTS
        FOR (i:SupplyChainInput)
        REQUIRE i.input_id IS UNIQUE
        """,
        """
        CREATE CONSTRAINT stage_id_unique IF NOT EXISTS
        FOR (s:Stage)
        REQUIRE s.stage_id IS UNIQUE
        """,
    ]

    for query in constraints:
        session.run(query).consume()

    print("Uniqueness constraints created.")


# --------------------------------------------------
# 6. IMPORT NODES
# --------------------------------------------------

def import_providers(session, providers):

    check_required_columns(
        providers,
        ["provider_id", "provider_type"],
        "providers_nodes.csv"
    )

    query = """
    UNWIND $rows AS row

    MERGE (p:Provider {provider_id: row.provider_id})
    SET p += row

    FOREACH (_ IN CASE
        WHEN toLower(toString(row.provider_type)) = 'organization'
        THEN [1] ELSE [] END |
        SET p:Organization
    )

    FOREACH (_ IN CASE
        WHEN toLower(toString(row.provider_type)) = 'country'
        THEN [1] ELSE [] END |
        SET p:Country
    )
    """

    import_in_batches(session, query, providers)

    print(f"Imported {len(providers)} Provider nodes.")


def import_inputs(session, inputs):

    check_required_columns(
        inputs,
        ["input_id"],
        "inputs_nodes.csv"
    )

    query = """
    UNWIND $rows AS row

    MERGE (i:SupplyChainInput {input_id: row.input_id})
    SET i += row
    """

    import_in_batches(session, query, inputs)

    print(f"Imported {len(inputs)} SupplyChainInput nodes.")


def import_stages(session, stages):

    check_required_columns(
        stages,
        ["stage_id"],
        "stages_nodes.csv"
    )

    query = """
    UNWIND $rows AS row

    MERGE (s:Stage {stage_id: row.stage_id})
    SET s += row
    """

    import_in_batches(session, query, stages)

    print(f"Imported {len(stages)} Stage nodes.")


# --------------------------------------------------
# 7. IMPORT RELATIONSHIPS
# --------------------------------------------------

def import_relationships(
    session,
    records,
    start_label,
    start_key,
    end_label,
    end_key,
    relationship_type,
    start_column,
    end_column,
    file_name
):

    check_required_columns(
        records,
        [start_column, end_column],
        file_name
    )

    # Remove endpoint columns from relationship properties.
    # Preserve all other CSV columns, including missing values.
    relationship_records = []

    for record in records:
        properties = {
            key: value
            for key, value in record.items()
            if key not in [start_column, end_column]
        }

        relationship_records.append({
            "start_id": str(record[start_column]),
            "end_id": str(record[end_column]),
            "properties": properties
        })

    query = f"""
    UNWIND $rows AS row

    MATCH (a:{start_label} {{{start_key}: row.start_id}})
    MATCH (b:{end_label} {{{end_key}: row.end_id}})

    CREATE (a)-[r:{relationship_type}]->(b)
    SET r += row.properties

    RETURN count(r) AS created
    """

    created = 0

    for start in range(0, len(relationship_records), 500):
        batch = relationship_records[start:start + 500]

        result = session.run(query, rows=batch)
        created += result.single()["created"]

    if created != len(records):
        raise RuntimeError(
            f"{relationship_type}: expected {len(records)} relationships "
            f"but created {created}. Check relationship endpoints."
        )

    print(f"Imported {created} {relationship_type} relationships.")


# --------------------------------------------------
# 8. VERIFY GRAPH COUNTS
# --------------------------------------------------

def verify_graph(session):

    print("\n========== GRAPH VERIFICATION ==========")

    checks = [
        ("Provider", "MATCH (n:Provider) RETURN count(n) AS total"),
        (
            "SupplyChainInput",
            "MATCH (n:SupplyChainInput) RETURN count(n) AS total"
        ),
        ("Stage", "MATCH (n:Stage) RETURN count(n) AS total"),
        ("PROVIDES", "MATCH ()-[r:PROVIDES]->() RETURN count(r) AS total"),
        (
            "GOES_INTO",
            "MATCH ()-[r:GOES_INTO]->() RETURN count(r) AS total"
        ),
        (
            "IS_TYPE_OF",
            "MATCH ()-[r:IS_TYPE_OF]->() RETURN count(r) AS total"
        ),
        (
            "IN_STAGE",
            "MATCH ()-[r:IN_STAGE]->() RETURN count(r) AS total"
        ),
    ]

    for name, query in checks:
        total = session.run(query).single()["total"]
        print(f"{name}: {total}")

    total_nodes = session.run(
        "MATCH (n) RETURN count(n) AS total"
    ).single()["total"]

    total_relationships = session.run(
        "MATCH ()-[r]->() RETURN count(r) AS total"
    ).single()["total"]

    print("---------------------------------------")
    print(f"TOTAL NODES: {total_nodes}")
    print(f"TOTAL RELATIONSHIPS: {total_relationships}")
    print("=======================================")


# --------------------------------------------------
# 9. MAIN EXECUTION
# --------------------------------------------------

def main():

    if not all([NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD]):
        raise ValueError(
            "Neo4j configuration is missing. Check backend/.env."
        )

    print("Loading semiconductor supply-chain CSV files...")

    providers = load_csv(CSV_FILES["providers"])
    inputs = load_csv(CSV_FILES["inputs"])
    stages = load_csv(CSV_FILES["stages"])

    provides = load_csv(CSV_FILES["provides"])
    goes_into = load_csv(CSV_FILES["goes_into"])
    is_type_of = load_csv(CSV_FILES["is_type_of"])
    in_stage = load_csv(CSV_FILES["in_stage"])

    print("\nCSV record counts:")
    print("Providers:", len(providers))
    print("Inputs:", len(inputs))
    print("Stages:", len(stages))
    print("PROVIDES:", len(provides))
    print("GOES_INTO:", len(goes_into))
    print("IS_TYPE_OF:", len(is_type_of))
    print("IN_STAGE:", len(in_stage))

    print(f"\nConnecting to Neo4j database: {DATABASE_NAME}")

    driver = GraphDatabase.driver(
        NEO4J_URI,
        auth=(NEO4J_USERNAME, NEO4J_PASSWORD)
    )

    try:
        driver.verify_connectivity()

        with driver.session(database=DATABASE_NAME) as session:

            # Prevent accidental duplicate imports.
            check_database_is_empty(session)

            create_constraints(session)

            print("\nImporting nodes...")
            import_providers(session, providers)
            import_inputs(session, inputs)
            import_stages(session, stages)

            print("\nImporting relationships...")

            import_relationships(
                session, provides,
                "Provider", "provider_id",
                "SupplyChainInput", "input_id",
                "PROVIDES",
                "provider_id", "provided_id",
                "provides_relationships.csv"
            )

            import_relationships(
                session, goes_into,
                "SupplyChainInput", "input_id",
                "SupplyChainInput", "input_id",
                "GOES_INTO",
                "input_id", "goes_into_id",
                "goes_into_relationships.csv"
            )

            import_relationships(
                session, is_type_of,
                "SupplyChainInput", "input_id",
                "SupplyChainInput", "input_id",
                "IS_TYPE_OF",
                "input_id", "is_type_of_id",
                "is_type_of_relationships.csv"
            )

            import_relationships(
                session, in_stage,
                "SupplyChainInput", "input_id",
                "Stage", "stage_id",
                "IN_STAGE",
                "input_id", "stage_id",
                "in_stage_relationships.csv"
            )

            verify_graph(session)

        print("\nSUCCESS: Semiconductor graph import completed!")

    finally:
        driver.close()


if __name__ == "__main__":
    main()
