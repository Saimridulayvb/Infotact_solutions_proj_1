"""
Dependency injection container for AtmoGraph v1 services.
"""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from atmograph.services.data_governance import DataGovernanceService
from atmograph.services.entity_resolution import EntityResolutionService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.nlp_service import NLPDisruptionService
from atmograph.services.risk_engine import RiskAssessmentEngine


@lru_cache(maxsize=1)
def get_graph_store(
    processed_dir: Optional[str] = None,
    state_path: Optional[str] = None,
) -> GraphStore:
    return GraphStore(
        processed_dir=Path(processed_dir) if processed_dir else None,
        state_path=Path(state_path) if state_path else None,
    )


@lru_cache(maxsize=1)
def get_governance_service() -> DataGovernanceService:
    return DataGovernanceService(get_graph_store())


@lru_cache(maxsize=1)
def get_analytics_service() -> GraphAnalyticsService:
    return GraphAnalyticsService(get_graph_store())


@lru_cache(maxsize=1)
def get_nlp_service() -> NLPDisruptionService:
    return NLPDisruptionService(get_graph_store())


@lru_cache(maxsize=1)
def get_resolution_service() -> EntityResolutionService:
    return EntityResolutionService(get_graph_store())


@lru_cache(maxsize=1)
def get_risk_engine() -> RiskAssessmentEngine:
    return RiskAssessmentEngine(get_graph_store(), get_analytics_service())


def clear_service_caches() -> None:
    """Clear cached service singletons (used by isolated integration tests)."""
    for fn in (
        get_risk_engine,
        get_resolution_service,
        get_nlp_service,
        get_analytics_service,
        get_governance_service,
        get_graph_store,
    ):
        fn.cache_clear()
