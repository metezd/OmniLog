"""The playtime limit is checked by the database, not on a value read earlier (US-11, #413).

Two requests at the same moment both read the old total. When the limit was checked on that value,
both passed and the total went over the limit. The tests make the same gap without threads: right
after the service has read the total, another connection raises it to the limit.
"""
import pytest

from app.core.database import SessionLocal
from app.models.entities import ChapterProgress, PlaytimeLog, UserLibrary
from app.services import chapter_service, library_service
from epic4_helpers import add_chapter
from helpers import add_to_library, create_media


def _set_in_other_session(model, row_id, minutes):
    other = SessionLocal()
    try:
        other.query(model).filter(model.id == row_id).update({model.playtime_minutes: minutes})
        other.commit()
    finally:
        other.close()


@pytest.fixture
def game(client, auth_headers, db):
    media = create_media(client, auth_headers, media_type="GAME")
    entry = add_to_library(client, auth_headers, media["id"], status="IN_PROGRESS")
    return {"entry_id": entry["id"], "chapter_id": add_chapter(db, media["id"], 1)}


def test_a_title_total_raised_meanwhile_still_stops_at_the_limit(client, auth_headers, game, db, monkeypatch):
    limit = library_service.MAX_TOTAL_TITLE_PLAYTIME_MINUTES
    real_get_own_entry = library_service._get_own_entry

    def read_then_raise(session, user, entry_id):
        entry = real_get_own_entry(session, user, entry_id)  # the service holds the old total, 0
        _set_in_other_session(UserLibrary, entry.id, limit)
        return entry

    monkeypatch.setattr(library_service, "_get_own_entry", read_then_raise)

    response = client.post(f"/library/{game['entry_id']}/playtime", json={"minutes": 1}, headers=auth_headers)

    assert response.status_code == 422
    db.expire_all()
    assert db.get(UserLibrary, game["entry_id"]).playtime_minutes == limit
    assert db.query(PlaytimeLog).filter(PlaytimeLog.library_entry_id == game["entry_id"]).count() == 0


def test_a_chapter_total_raised_meanwhile_still_stops_at_the_limit(client, auth_headers, game, db, monkeypatch):
    url = f"/library/{game['entry_id']}/chapters/{game['chapter_id']}/playtime"
    assert client.post(url, json={"minutes": 5}, headers=auth_headers).status_code == 201
    limit = chapter_service.MAX_TOTAL_PLAYTIME_MINUTES
    real_find_progress = chapter_service._find_progress

    def read_then_raise(session, entry_pk, chapter_pk):
        progress = real_find_progress(session, entry_pk, chapter_pk)  # the service holds 5
        if progress is not None:
            _set_in_other_session(ChapterProgress, progress.id, limit)
        return progress

    monkeypatch.setattr(chapter_service, "_find_progress", read_then_raise)

    response = client.post(url, json={"minutes": 1}, headers=auth_headers)

    assert response.status_code == 422
    db.expire_all()
    progress = (
        db.query(ChapterProgress)
        .filter(ChapterProgress.library_entry_id == game["entry_id"], ChapterProgress.chapter_id == game["chapter_id"])
        .one()
    )
    assert progress.playtime_minutes == limit
    assert db.query(PlaytimeLog).filter(PlaytimeLog.chapter_progress_id == progress.id).count() == 1
