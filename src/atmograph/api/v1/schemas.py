"""
Pydantic request schemas for AtmoGraph API v1.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ArticleAnalyzeRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=500)
    description: str = Field("", max_length=5000)
    source: str = Field("Manual Submission", max_length=200)
    source_url: Optional[str] = Field(None, max_length=1000)
    published_at: Optional[str] = Field(None, max_length=100)
    persist_to_graph: bool = Field(True)


class RSSIngestRequest(BaseModel):
    feed_url: str = Field(..., min_length=8, max_length=1000)
    limit: int = Field(5, ge=1, le=25)
    persist_to_graph: bool = Field(True)


class DisruptionVerifyRequest(BaseModel):
    verification_status: Literal["VERIFIED", "UNVERIFIED", "NEEDS_REVIEW", "REJECTED"]
    reviewer_note: Optional[str] = Field(None, max_length=500)


class ManualIngestRequest(BaseModel):
    records: List[Dict[str, Any]] = Field(..., min_length=1)
    record_type: str = Field("disruption_or_supply", max_length=100)
    source_name: str = Field("manual_api_submission", max_length=200)
    is_simulated: bool = Field(False)


class Neo4jSyncRequest(BaseModel):
    dry_run: bool = Field(True)


class RippleSimulateRequest(BaseModel):
    target_type: Literal["PROVIDER", "INPUT", "COUNTRY", "DISRUPTION_EVENT"]
    target_id: str = Field(..., min_length=1, max_length=100)
    severity: int = Field(7, ge=1, le=10)
    max_depth: int = Field(4, ge=1, le=6)
    decay_factor: float = Field(0.72, gt=0.1, le=1.0)


class DigitalTwinScenarioRequest(BaseModel):
    scenario_name: str = Field(..., min_length=3, max_length=200)
    target_type: Literal["PROVIDER", "INPUT", "COUNTRY", "DISRUPTION_EVENT"]
    target_id: str = Field(..., min_length=1, max_length=100)
    disruption_type: Literal[
        "SUPPLIER_SHUTDOWN",
        "SUPPLIER_BANKRUPTCY",
        "PORT_CONGESTION",
        "SHIPPING_DELAY",
        "NATURAL_DISASTER",
        "EXPORT_RESTRICTION",
        "INPUT_SHORTAGE",
        "COUNTRY_DISRUPTION",
    ] = "SUPPLIER_SHUTDOWN"
    severity: int = Field(8, ge=1, le=10)
    duration_days: int = Field(30, ge=1, le=365)
    capacity_reduction: float = Field(0.85, ge=0.05, le=1.0)
    max_depth: int = Field(4, ge=1, le=6)
    decay_factor: float = Field(0.72, gt=0.1, le=1.0)


class ScenarioCompareRequest(BaseModel):
    scenario_ids: List[str] = Field(..., min_length=2, max_length=10)


class MLPredictionRequest(BaseModel):
    target_type: Literal["PROVIDER", "INPUT", "COUNTRY", "DISRUPTION_EVENT"] = "PROVIDER"
    target_id: str = Field("P88", min_length=1, max_length=100)
    severity: int = Field(8, ge=1, le=10)
    model_type: Literal["gat", "gcn", "graphsage", "baseline_sklearn"] = "gat"
    top_k: int = Field(15, ge=1, le=50)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["ADMIN", "ANALYST"] = "ANALYST"
