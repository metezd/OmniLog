"""The diary shows the status in the words of the library page, not the raw value (#462)."""
import importlib.util
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text

from app.models.entities import DiaryEntry, User, WatchStatus
from app.services.library_service import STATUS_LABELS
from helpers import add_to_library

MIGRATION = Path(__file__).resolve().parents[2] / "backend/migrations/versions/0018_diary_status_labels.py"


def _details(client, headers, action):
    return [e["details"] for e in client.get("/diary", headers=headers).json() if e["action"] == action]


def test_every_status_has_a_label():
    assert set(STATUS_LABELS) == set(WatchStatus)


def test_adding_a_title_shows_a_readable_status(client, auth_headers, media_item):
    add_to_library(client, auth_headers, media_item["id"], status="PLAN_TO_WATCH")

    assert _details(client, auth_headers, "LIBRARY_ADDED") == ["Added with status Plan to watch"]


@pytest.mark.parametrize(
    ("status", "label"),
    [("IN_PROGRESS", "In progress"), ("COMPLETED", "Completed"), ("DROPPED", "Dropped")],
)
def test_a_status_change_shows_a_readable_status(client, auth_headers, library_entry, status, label):
    response = client.patch(f"/library/{library_entry['id']}", json={"status": status}, headers=auth_headers)
    assert response.status_code == 200, response.text

    assert _details(client, auth_headers, "STATUS_CHANGED") == [f"Status changed to {label}"]


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0018", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(db, step):
    migration = _load_migration()
    with Operations.context(MigrationContext.configure(db.connection())):
        getattr(migration, step)()


def test_the_migration_rewrites_saved_events_and_can_be_undone(client, auth_headers, db):
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]
    rows = [
        ("LIBRARY_ADDED", "Added with status PLAN_TO_WATCH"),
        ("STATUS_CHANGED", "Status changed to COMPLETED"),
        ("RATED", "Rated 8"),
        # Only the whole text of these two actions is changed
        ("LIST_CREATED", "Status changed to DROPPED"),
    ]
    for action, details in rows:
        db.add(DiaryEntry(user_id=user_id, action=action, details=details))
    db.commit()
    query = text("SELECT action, details FROM diary_entries WHERE user_id = :u ORDER BY id")

    _run(db, "upgrade")
    assert db.execute(query, {"u": user_id}).all() == [
        ("LIBRARY_ADDED", "Added with status Plan to watch"),
        ("STATUS_CHANGED", "Status changed to Completed"),
        ("RATED", "Rated 8"),
        ("LIST_CREATED", "Status changed to DROPPED"),
    ]

    _run(db, "downgrade")
    assert db.execute(query, {"u": user_id}).all() == rows
    db.rollback()
