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
