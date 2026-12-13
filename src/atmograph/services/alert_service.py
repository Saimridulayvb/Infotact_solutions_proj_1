"""
Real-Time Notification & Alert Management Service for AtmoGraph.

Only emits alerts grounded in actual detected disruptions, high-risk thresholds,
scenario completions, or database connectivity state changes. Supports read/unread
tracking, acknowledgment, and WebSocket broadcasting.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from fastapi import WebSocket


class AlertService:
    """Stores operational alerts and pushes real-time updates to WebSocket clients."""

    def __init__(self, store_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent.parent.parent.parent / "data" / "processed"
        self.store_path = Path(store_path) if store_path else base_dir / "runtime_alerts.json"
        self.alerts: List[Dict[str, Any]] = []
        self.connections: Set[WebSocket] = set()
        self._load()

    def _load(self) -> None:
        if self.store_path.exists():
            try:
                self.alerts = json.loads(self.store_path.read_text(encoding="utf-8"))
            except Exception:
                self.alerts = []

    def _save(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(self.alerts[-200:], indent=2), encoding="utf-8")

    def emit_alert(
        self,
        category: str,
        severity: str,
        title: str,
        message: str,
        entity_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        # Deduplicate identical unread alerts cleanly
        for existing in self.alerts[-20:]:
            if (
                not existing.get("is_read")
                and existing.get("category") == category
                and existing.get("title") == title
                and existing.get("entity_id") == entity_id
            ):
                return existing

        alert = {
            "alert_id": f"al_{uuid.uuid4().hex[:8]}",
            "category": category,
            "severity": severity,
            "title": title,
            "message": message,
            "entity_id": entity_id,
            "metadata": metadata or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_read": False,
            "acknowledged_by": None,
        }
        self.alerts.append(alert)
        self._save()
        self._schedule_broadcast(alert)
        return alert

    def _schedule_broadcast(self, alert: Dict[str, Any]) -> None:
        if not self.connections:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(alert))
        except RuntimeError:
            # Sync call outside active event loop (e.g., direct unit tests)
            pass

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.connections):
            try:
                await ws.send_json({"type": "ALERT_CREATED", "alert": payload})
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)

    def list_alerts(self, unread_only: bool = False) -> Dict[str, Any]:
        items = list(reversed(self.alerts))
        if unread_only:
            items = [a for a in items if not a.get("is_read")]
        unread_count = sum(1 for a in self.alerts if not a.get("is_read"))
        return {"total": len(items), "unread_count": unread_count, "items": items}

    def mark_read(self, alert_id: str, actor: str = "system") -> Optional[Dict[str, Any]]:
        for a in self.alerts:
            if a["alert_id"] == alert_id:
                a["is_read"] = True
                a["acknowledged_by"] = actor
                a["acknowledged_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
                return a
        return None

    def mark_all_read(self, actor: str = "system") -> int:
        changed = 0
        now = datetime.now(timezone.utc).isoformat()
        for a in self.alerts:
            if not a.get("is_read"):
                a["is_read"] = True
                a["acknowledged_by"] = actor
                a["acknowledged_at"] = now
                changed += 1
        if changed:
            self._save()
        return changed
