
from functools import lru_cache
from pathlib import Path
import json
import sys

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Literal


# ============================================================
# 1. PROJECT PATH AND IMPORTS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import analyze_disruption_impact as analysis


# ============================================================
# 2. FASTAPI APPLICATION
# ============================================================

app = FastAPI(
    title="AtmoGraph API",
    description="Semiconductor Supply Chain Disruption Impact Analysis",
    version="1.0.0"
)


# ============================================================
# 3. REQUEST MODEL
# ============================================================

class DisruptionRequest(BaseModel):

    scenario_type: Literal["INPUT", "PROVIDER"]

    scenario_id: str = Field(
        min_length=1,
        description="Input ID (N8) or Provider ID (P58)"
    )


# ============================================================
# 4. LOAD AND CACHE DATA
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
# 5. CONVERT DATAFRAME TO JSON-SAFE RECORDS
# ============================================================

def dataframe_to_records(dataframe):

    json_data = dataframe.to_json(
        orient="records"
    )

    return json.loads(json_data)


# ============================================================
# 6. CREATE DISRUPTION SCENARIO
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
# 7. RUN DISRUPTION ANALYSIS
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
# 8. ROOT ENDPOINT
# ============================================================

@app.get("/")
def root():

    return {
        "project": "AtmoGraph",
        "message": "Supply Chain Disruption Analysis API",
        "status": "running",
        "documentation": "/docs"
    }


# ============================================================
# 9. HEALTH ENDPOINT
# ============================================================

@app.get("/health")
def health():

    return {
        "status": "healthy",
        "service": "AtmoGraph API"
    }


# ============================================================
# 10. GRAPH SUMMARY ENDPOINT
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
# 11. DISRUPTION ANALYSIS ENDPOINT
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
