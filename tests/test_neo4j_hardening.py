"""
Unit & mocked integration tests for unified NEO4J_DATABASE configuration,
Neo4jClient connection lifecycle, Neo4jIngester batch execution, and
GraphStore Neo4j/NetworkX dual-mode operation.
"""

from pathlib import Path
from unittest.mock import MagicMock

from atmograph.config import Config
from atmograph.neo4j.client import Neo4jClient
from atmograph.neo4j.ingester import Neo4jIngester
from atmograph.services.graph_store import GraphStore


def test_unified_neo4j_database_env_configuration(monkeypatch):
    monkeypatch.setenv("NEO4J_DATABASE", "custom-semiconductor-db")
    monkeypatch.setenv("NEO4J_URI", "bolt://neo4j-host:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "atmograph_user")
    monkeypatch.setenv("NEO4J_PASSWORD", "test_only_placeholder")

    cfg = Config.load()
    assert cfg.neo4j.database == "custom-semiconductor-db"
    assert cfg.validate_timeouts() is True

    client = Neo4jClient()
    assert client.get_database_name() == "custom-semiconductor-db"
    assert client.get_uri() == "bolt://neo4j-host:7687"


def test_neo4j_ingester_mocked_driver_lifecycle():
    mock_session = MagicMock()
    mock_driver = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session

    client = Neo4jClient(uri="bolt://mock:7687", username="u", password="p", database="atmograph-semiconductor")
    client._driver = mock_driver

    ingester = Neo4jIngester(client=client, batch_size=2)
    assert ingester.is_ingester_ready() is True
    assert ingester.apply_schema() is True
    assert mock_session.run.call_count >= 5

    mock_session.run.reset_mock()
    count = ingester.ingest_batch("UNWIND $batch AS row RETURN row", [{"id": 1}, {"id": 2}, {"id": 3}])
    assert count == 3
    assert mock_session.run.call_count == 2  # 2 batches for 3 items with batch_size=2

    client.close()
    mock_driver.close.assert_called_once()
    assert client.is_active() is False


def test_graph_store_mocked_neo4j_sync_and_fallback(monkeypatch, tmp_path: Path):
    processed_dir = Path(__file__).resolve().parent.parent / "data" / "processed"
    store = GraphStore(processed_dir=processed_dir, state_path=tmp_path / "state.json")

    # 1. Explicit fallback check when env not configured
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("NEO4J_USERNAME", raising=False)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    status = store.check_neo4j_connection()
    assert status["neo4j_connected"] is False
    assert status["storage_mode"] == "networkx_fallback"

    # 2. Mocked live Neo4j sync
    mock_session = MagicMock()
    mock_driver = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session

    monkeypatch.setenv("NEO4J_URI", "bolt://mock:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "mock_pw")
    monkeypatch.setenv("NEO4J_DATABASE", "atmograph-semiconductor")
    monkeypatch.setattr("atmograph.neo4j.client.GraphDatabase.driver", lambda *a, **kw: mock_driver)

    sync_res = store.sync_to_neo4j(dry_run=False)
    assert sync_res["executed"] is True
    assert sync_res["mode"] == "live_neo4j"
    assert sync_res["neo4j_status"]["database"] == "atmograph-semiconductor"
    assert mock_session.run.call_count >= 20
