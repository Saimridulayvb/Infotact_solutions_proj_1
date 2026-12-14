
from functools import lru_cache
from pathlib import Path
import json
import sys
import os

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal

from dotenv import load_dotenv
from neo4j import GraphDatabase


# ============================================================
# 1. PROJECT PATH AND IMPORTS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import analyze_disruption_impact as analysis


# ============================================================
# 2. NEO4J DATABASE CONFIGURATION
# ============================================================

load_dotenv(BASE_DIR / "backend" / ".env")

NEO4J_DATABASE = "atmograph-semiconductor"


@lru_cache(maxsize=1)
def get_neo4j_driver():

    uri = os.getenv("NEO4J_URI")
    username = os.getenv("NEO4J_USERNAME")
    password = os.getenv("NEO4J_PASSWORD")

    if not all([uri, username, password]):
        raise RuntimeError(
            "Neo4j configuration missing in backend/.env"
        )

    return GraphDatabase.driver(
        uri,
        auth=(username, password)
    )


# ============================================================
# 3. FASTAPI APPLICATION
# ============================================================

app = FastAPI(
    title="AtmoGraph API",
    description=(
        "Semiconductor Supply Chain Disruption "
        "Impact Analysis with Neo4j Integration"
    ),
    version="2.0.0"
)


# ============================================================
# 3A. CORS CONFIGURATION FOR REACT FRONTEND
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# 4. REQUEST MODEL
# ============================================================

class DisruptionRequest(BaseModel):

    scenario_type: Literal["INPUT", "PROVIDER"]

    scenario_id: str = Field(
        min_length=1,
        description="Input ID (N8) or Provider ID (P58)"
    )


# ============================================================
# 5. LOAD AND CACHE DATA
# ============================================================

@lru_cache(maxsize=1)
def get_data():

    return analysis.load_data()


@lru_cache(maxsize=1)
def get_dependency_graph():

    data = get_data()

    return analysis.build_graph(
        data["dependencies"]
    )


# ============================================================
# 6. CONVERT DATAFRAME TO JSON-SAFE RECORDS
# ============================================================

def dataframe_to_records(dataframe):

    json_data = dataframe.to_json(
        orient="records"
    )

    return json.loads(json_data)


# ============================================================
# 7. CREATE DISRUPTION SCENARIO
# ============================================================

def create_api_scenario(request, data):

    scenario_type = request.scenario_type
    scenario_id = request.scenario_id.strip().upper()

    if not scenario_id:
        raise HTTPException(
            status_code=400,
            detail="Scenario ID cannot be empty."
        )

    if scenario_type == "INPUT":

        inputs = data["inputs"]

        matching = inputs[
            inputs["input_id"]
            .astype(str)
            .str.strip()
            .str.upper()
            == scenario_id
        ]

        if matching.empty:

            raise HTTPException(
                status_code=404,
                detail=f"Input ID {scenario_id} not found."
            )

        input_name = matching.iloc[0]["input_name"]

        return {
            "scenario_type": "INPUT",
            "scenario_id": scenario_id,
            "scenario_name": str(input_name),
            "source_inputs": [scenario_id]
        }

    if scenario_type == "PROVIDER":

        providers = data["providers"]

        matching = providers[
            providers["provider_id"]
            .astype(str)
            .str.strip()
            .str.upper()
            == scenario_id
        ]

        if matching.empty:

            raise HTTPException(
                status_code=404,
                detail=f"No supply records found for provider {scenario_id}."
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
            "scenario_id": scenario_id,
            "scenario_name": str(provider_name),
            "source_inputs": source_inputs
        }


# ============================================================
# 8. RUN DISRUPTION ANALYSIS
# ============================================================

def run_disruption_analysis(scenario, data, graph):

    results = analysis.trace_multiple_sources(
        scenario["source_inputs"],
        graph
    )

    affected_inputs = analysis.create_affected_inputs(
        results,
        data["inputs"],
        scenario
    )

    affected_providers = analysis.create_affected_providers(
        results,
        data["providers"],
        data["provider_ranking"]
    )

    affected_stages = analysis.create_affected_stages(
        results,
        data["stages"]
    )

    concentration = analysis.create_concentration_report(
        results,
        data["concentration"]
    )

    coverage = analysis.create_coverage_report(
        results,
        data["providers"],
        data["provider_ranking"]
    )

    summary = analysis.create_summary(
        scenario,
        results,
        affected_providers,
        affected_stages,
        coverage,
        concentration
    )

    return {
        "summary": dataframe_to_records(summary),
        "affected_inputs": dataframe_to_records(affected_inputs),
        "affected_providers": dataframe_to_records(affected_providers),
        "affected_stages": dataframe_to_records(affected_stages),
        "supplier_concentration": dataframe_to_records(concentration),
        "data_coverage": dataframe_to_records(coverage)
    }


# ============================================================
# 9. ROOT ENDPOINT
# ============================================================

@app.get("/")
def root():

    return {
        "project": "AtmoGraph",
        "message": "Supply Chain Disruption Analysis API",
        "status": "running",
        "database": NEO4J_DATABASE,
        "documentation": "/docs"
    }


# ============================================================
# 10. API HEALTH ENDPOINT
# ============================================================

@app.get("/health")
def health():

    return {
        "status": "healthy",
        "service": "AtmoGraph API"
    }


# ============================================================
# 11. EXISTING GRAPH SUMMARY ENDPOINT
# ============================================================

@app.get("/graph/summary")
def graph_summary():

    try:

        data = get_data()
        graph = get_dependency_graph()

        return {
            "project": "AtmoGraph",
            "graph_type": "Directed Dependency Graph",
            "total_inputs": int(
                data["inputs"]["input_id"].nunique()
            ),
            "dependency_relationships": int(
                data["dependencies"].shape[0]
            ),
            "unique_dependency_nodes": len(
                set(graph.keys()).union(
                    target
                    for targets in graph.values()
                    for target in targets
                )
            ),
            "provider_records": int(
                data["providers"].shape[0]
            ),
            "production_stages": int(
                data["stages"]["stage_id"].nunique()
            )
        }

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=str(error)
        )


# ============================================================
# 12. EXISTING DISRUPTION ANALYSIS ENDPOINT
# ============================================================

@app.post("/analyze/disruption")
def analyze_disruption(request: DisruptionRequest):

    try:

        data = get_data()
        graph = get_dependency_graph()

        scenario = create_api_scenario(
            request,
            data
        )

        results = run_disruption_analysis(
            scenario,
            data,
            graph
        )

        return {
            "status": "success",
            "scenario": scenario,
            "analysis": results
        }

    except HTTPException:
        raise

    except (FileNotFoundError, KeyError, ValueError) as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {str(error)}"
        )


# ============================================================
# 13. NEO4J HEALTH CHECK
# ============================================================

@app.get("/neo4j/health")
def neo4j_health():

    try:

        driver = get_neo4j_driver()

        driver.verify_connectivity()

        with driver.session(
            database=NEO4J_DATABASE
        ) as session:

            result = session.run(
                "RETURN 'Connected to Neo4j' AS message"
            )

            message = result.single()["message"]

        return {
            "status": "connected",
            "database": NEO4J_DATABASE,
            "message": message
        }

    except Exception as error:

        raise HTTPException(
            status_code=503,
            detail=f"Neo4j connection failed: {str(error)}"
        )


# ============================================================
# 14. NEO4J GRAPH SUMMARY
# ============================================================

@app.get("/neo4j/summary")
def neo4j_summary():

    try:

        driver = get_neo4j_driver()

        with driver.session(
            database=NEO4J_DATABASE
        ) as session:

            node_result = session.run("""
                MATCH (n)
                RETURN count(n) AS total_nodes
            """)

            total_nodes = node_result.single()["total_nodes"]

            relationship_result = session.run("""
                MATCH ()-[r]->()
                RETURN count(r) AS total_relationships
            """)

            total_relationships = (
                relationship_result.single()["total_relationships"]
            )

            label_result = session.run("""
                CALL db.labels()
                YIELD label
                RETURN collect(label) AS labels
            """)

            labels = label_result.single()["labels"]

            relationship_types_result = session.run("""
                CALL db.relationshipTypes()
                YIELD relationshipType
                RETURN collect(relationshipType) AS relationship_types
            """)

            relationship_types = (
                relationship_types_result.single()["relationship_types"]
            )

            node_counts = {}

            for label in labels:

                result = session.run(
                    f"MATCH (n:`{label}`) RETURN count(n) AS total"
                )

                node_counts[label] = result.single()["total"]

            relationship_counts = {}

            for rel_type in relationship_types:

                result = session.run(
                    f"MATCH ()-[r:`{rel_type}`]->() "
                    "RETURN count(r) AS total"
                )

                relationship_counts[rel_type] = (
                    result.single()["total"]
                )

        return {
            "status": "success",
            "project": "AtmoGraph",
            "database": NEO4J_DATABASE,
            "total_nodes": total_nodes,
            "total_relationships": total_relationships,
            "node_counts": node_counts,
            "relationship_counts": relationship_counts
        }

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Neo4j summary failed: {str(error)}"
        )


# ============================================================
# 15. NEO4J GRAPH SCHEMA
# ============================================================

@app.get("/neo4j/schema")
def neo4j_schema():

    try:

        driver = get_neo4j_driver()

        with driver.session(
            database=NEO4J_DATABASE
        ) as session:

            labels_result = session.run("""
                CALL db.labels()
                YIELD label
                RETURN collect(label) AS labels
            """)

            labels = labels_result.single()["labels"]

            relationships_result = session.run("""
                CALL db.relationshipTypes()
                YIELD relationshipType
                RETURN collect(relationshipType) AS types
            """)

            relationship_types = (
                relationships_result.single()["types"]
            )

            properties_result = session.run("""
                MATCH (n)
                UNWIND labels(n) AS label
                UNWIND keys(n) AS property
                RETURN label, collect(DISTINCT property) AS properties
            """)

            node_properties = {}

            for record in properties_result:
                node_properties[record["label"]] = (
                    record["properties"]
                )

        return {
            "status": "success",
            "database": NEO4J_DATABASE,
            "node_labels": labels,
            "relationship_types": relationship_types,
            "node_properties": node_properties
        }

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Schema retrieval failed: {str(error)}"
        )


# ============================================================
# 16. NEO4J GRAPH DATA FOR SUPPLY CHAIN EXPLORER
# ============================================================

@app.get("/neo4j/graph")
def neo4j_graph(limit: int = 100):

    if limit < 1 or limit > 500:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 500."
        )

    try:

        driver = get_neo4j_driver()

        nodes = {}
        edges = []

        with driver.session(
            database=NEO4J_DATABASE
        ) as session:

            result = session.run("""
                MATCH (source)-[r]->(target)
                RETURN
                    elementId(source) AS source_id,
                    labels(source) AS source_labels,
                    properties(source) AS source_properties,
                    elementId(target) AS target_id,
                    labels(target) AS target_labels,
                    properties(target) AS target_properties,
                    elementId(r) AS relationship_id,
                    type(r) AS relationship_type
                LIMIT $limit
            """, limit=limit)

            for record in result:

                source_id = record["source_id"]
                target_id = record["target_id"]

                nodes[source_id] = {
                    "id": source_id,
                    "labels": record["source_labels"],
                    "properties": record["source_properties"]
                }

                nodes[target_id] = {
                    "id": target_id,
                    "labels": record["target_labels"],
                    "properties": record["target_properties"]
                }

                edges.append({
                    "id": record["relationship_id"],
                    "source": source_id,
                    "target": target_id,
                    "type": record["relationship_type"]
                })

        return {
            "status": "success",
            "database": NEO4J_DATABASE,
            "total_nodes_returned": len(nodes),
            "total_relationships_returned": len(edges),
            "nodes": list(nodes.values()),
            "edges": edges
        }

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Graph retrieval failed: {str(error)}"
        )


# ============================================================
# 17. SHUTDOWN DATABASE CONNECTION
# ============================================================

@app.on_event("shutdown")
def shutdown_event():

    if get_neo4j_driver.cache_info().currsize > 0:
        get_neo4j_driver().close()
        get_neo4j_driver.cache_clear()
