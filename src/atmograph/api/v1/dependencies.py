"""
Dependency injection container for AtmoGraph v1 services.
"""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from atmograph.ml.pipeline import GraphMLPipeline
from atmograph.services.alert_service import AlertService
from atmograph.services.auth_service import AuthAndAuditService, SlidingWindowRateLimiter
from atmograph.services.data_governance import DataGovernanceService
from atmograph.services.digital_twin import DigitalTwinService
from atmograph.services.entity_resolution import EntityResolutionService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.mitigation_engine import MitigationEngine
from atmograph.services.nlp_service import NLPDisruptionService
from atmograph.services.report_service import ReportService
from atmograph.services.ripple_engine import RippleEffectEngine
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


@lru_cache(maxsize=1)
def get_ripple_engine() -> RippleEffectEngine:
    return RippleEffectEngine(get_graph_store(), get_analytics_service())


@lru_cache(maxsize=1)
def get_mitigation_engine() -> MitigationEngine:
    return MitigationEngine(get_graph_store(), get_analytics_service())


@lru_cache(maxsize=1)
def get_digital_twin_service() -> DigitalTwinService:
    return DigitalTwinService(
        get_graph_store(),
        get_analytics_service(),
        get_ripple_engine(),
        get_risk_engine(),
        get_mitigation_engine(),
    )


@lru_cache(maxsize=1)
def get_ml_pipeline() -> GraphMLPipeline:
    return GraphMLPipeline(
        get_graph_store(),
        get_analytics_service(),
        get_ripple_engine(),
    )


@lru_cache(maxsize=1)
def get_auth_audit_service() -> AuthAndAuditService:
    return AuthAndAuditService()


@lru_cache(maxsize=1)
def get_alert_service() -> AlertService:
    return AlertService()


@lru_cache(maxsize=1)
def get_report_service() -> ReportService:
    return ReportService(
        get_graph_store(),
        get_analytics_service(),
        get_risk_engine(),
        get_digital_twin_service(),
    )


@lru_cache(maxsize=1)
def get_rate_limiter() -> SlidingWindowRateLimiter:
    return SlidingWindowRateLimiter(max_requests=200, window_seconds=60)


def clear_service_caches() -> None:
    """Clear cached service singletons (used by isolated integration tests)."""
    for fn in (
        get_rate_limiter,
        get_report_service,
        get_alert_service,
        get_auth_audit_service,
        get_ml_pipeline,
        get_digital_twin_service,
        get_mitigation_engine,
        get_ripple_engine,
        get_risk_engine,
        get_resolution_service,
        get_nlp_service,
        get_analytics_service,
        get_governance_service,
        get_graph_store,
    ):
        fn.cache_clear()
