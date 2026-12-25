"""``build_application()``: one shared database, no side effects, clean exit."""
from __future__ import annotations

import socket
from dataclasses import fields

import pytest

from Core.composition_root import ApplicationGraph, build_application
from Database.database_manager import DatabaseManager


def _parts(value: object, seen: dict[int, object]) -> dict[int, object]:
    """Every AIOS object reachable from ``value`` through its attributes."""
    if id(value) in seen or type(value).__module__.split(".")[0] not in {
        "Business", "Core", "Orchestration", "Repository", "Services", "Database"
    }:
        return seen
    seen[id(value)] = value
    for part in getattr(value, "__dict__", {}).values():
        for item in part if isinstance(part, (list, tuple)) else [part]:
            _parts(item, seen)
    return seen


def test_every_part_uses_the_one_database_and_nothing_touches_disk_or_network(tmp_path, monkeypatch) -> None:
    db = tmp_path / "app.db"
    monkeypatch.setenv("DB_PATH", str(db))
    monkeypatch.setattr(socket.socket, "connect", lambda *args: pytest.fail("network used while building"))
    with build_application() as graph:
        assert all(getattr(graph, f.name) is not None for f in fields(ApplicationGraph))
        parts = {}
        for f in fields(ApplicationGraph):
            _parts(getattr(graph, f.name), parts)
        managers = {id(p) for p in parts.values() if isinstance(p, DatabaseManager)}
        assert managers == {id(graph.database_manager)}
        # The same instance, not a second copy with its own state.
        engine = graph.paper_trading_engine
        assert engine._position_repository is graph.position_repository
        assert engine._notification_manager is graph.notification_manager
        assert graph.notification_manager._dispatcher is graph.notification_dispatcher
    assert not db.exists()


def test_two_graphs_are_independent(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "app.db"))
    with build_application() as one, build_application() as two:
        assert one.database_manager is not two.database_manager
        assert one.paper_trading_engine is not two.paper_trading_engine
