"""Fewer calls to the outside catalog services before production (#458, NFR-04).

- An empty search page browses the saved catalog only (GET /catalog/browse): no IGDB or TMDB call.
- The Twitch access token of IGDB is kept in Redis, so a restart does not sign in again.
- Concurrent identical cache misses (search and title details) send one outside call, not many.
- The calls to TMDB are spaced like the calls to IGDB (TMDB_MAX_REQUESTS_PER_SECOND).
- POST /library loads the details of a new title after the answer, not before it.
- A trigram index serves the ILIKE of the saved-title fallback.
"""
import itertools
import threading
import time

import pytest
from sqlalchemy import text

from app.core import background, cache, config
from app.core.clock import utc_now
from app.core.database import SessionLocal
from app.integrations import igdb, tmdb
from app.integrations.common import ExternalDetails, ExternalServiceError, ExternalTitle
from app.models.entities import MediaItem, MediaType
from app.services import catalog_service
from helpers import add_to_library, new_credentials, register_and_login, unique

_outside_ids = itertools.count(60_000_000 + time.time_ns() % 900_000_000)


def saved_title(db, media_type: MediaType, title: str = None, external_id: int = None) -> MediaItem:
    item = MediaItem(
        title=title or unique(media_type.value.lower()),
        media_type=media_type,
        external_api_id=external_id if external_id is not None else next(_outside_ids),
    )
    db.add(item)
    db.commit()
    return item


def wait_until(condition, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition was not met in time"
        time.sleep(0.01)


# ---------------------------------------------------------------- empty search: DB-only browse
def browsed_ids(db, media_type: MediaType, monkeypatch) -> list[int]:
    """Every saved title of the type in browse order. The tests share one database, so the
    endpoint limit of 50 could leave out a title that a test just saved."""
    monkeypatch.setattr(catalog_service, "BROWSE_MAX_LIMIT", 100_000)
    return [item.id for item in catalog_service.browse_catalog(db, media_type, 100_000)]


def test_browse_answers_saved_titles_of_the_type_without_an_outside_call(client, auth_headers, fake_external_apis, db):
    saved_title(db, MediaType.MOVIE)
    fake_external_apis.calls.clear()

    response = client.get("/catalog/browse", params={"type": "MOVIE"}, headers=auth_headers)

    assert response.status_code == 200, response.text
    assert 1 <= len(response.json()) <= catalog_service.BROWSE_DEFAULT_LIMIT
    assert all(entry["media_type"] == "MOVIE" for entry in response.json())
    assert {"id", "title", "genres"} <= set(response.json()[0])
    assert fake_external_apis.count() == 0


def test_browse_lists_only_titles_of_the_type(db, fake_external_apis, monkeypatch):
    movie = saved_title(db, MediaType.MOVIE)
    game = saved_title(db, MediaType.GAME)

    ids = browsed_ids(db, MediaType.MOVIE, monkeypatch)

    assert movie.id in ids
    assert game.id not in ids
    assert fake_external_apis.count() == 0


def test_browse_puts_titles_in_more_libraries_first(client, auth_headers, fake_external_apis, db, monkeypatch):
    popular = saved_title(db, MediaType.SERIES)
    quiet = saved_title(db, MediaType.SERIES)
    other_user = register_and_login(client, new_credentials())
    for headers in (auth_headers, other_user):
        add_to_library(client, headers, popular.id)
    add_to_library(client, auth_headers, quiet.id)
    background.wait_idle()

    ids = browsed_ids(db, MediaType.SERIES, monkeypatch)

    assert ids.index(popular.id) < ids.index(quiet.id)


def test_browse_keeps_to_the_limit(client, auth_headers, db):
    for _ in range(3):
        saved_title(db, MediaType.GAME)

    response = client.get("/catalog/browse", params={"type": "GAME", "limit": 2}, headers=auth_headers)

    assert response.status_code == 200
    assert len(response.json()) == 2


@pytest.mark.parametrize("params", [{}, {"type": "BOOK"}, {"type": "GAME", "limit": 0}, {"type": "GAME", "limit": 51}])
def test_browse_refuses_a_wrong_type_or_limit(client, auth_headers, params):
    assert client.get("/catalog/browse", params=params, headers=auth_headers).status_code == 422


def test_browse_needs_a_login(client):
    assert client.get("/catalog/browse", params={"type": "GAME"}).status_code == 401


# ---------------------------------------------------------------- IGDB token in Redis
def forget_token_in_memory(monkeypatch):
    """What a restart does: the process forgets its token, Redis keeps it."""
    monkeypatch.setattr(igdb, "_access_token", None)
    monkeypatch.setattr(igdb, "_access_token_expires_at", 0.0)


def test_the_igdb_token_is_kept_in_redis_with_its_lifetime(client, auth_headers, fake_external_apis):
    client.get("/catalog/search", params={"q": "Life is Strange", "type": "GAME"}, headers=auth_headers)

    stored = cache.get_json(igdb.TOKEN_CACHE_KEY)
    assert stored["access_token"] == "test-access-token-1"
    redis = cache.redis_client()
    if redis is not None:
        # The fake answers expires_in=3600, and the token is renewed 60 seconds early
        assert 3500 < redis.ttl(igdb.TOKEN_CACHE_KEY) <= 3540


def test_a_restart_reuses_the_token_from_redis(client, auth_headers, fake_external_apis, monkeypatch):
    client.get("/catalog/search", params={"q": "Life is Strange", "type": "GAME"}, headers=auth_headers)
    assert fake_external_apis.count("twitch") == 1
    forget_token_in_memory(monkeypatch)

    response = client.get("/catalog/search", params={"q": "Before the Storm", "type": "GAME"}, headers=auth_headers)

    assert response.status_code == 200
    assert fake_external_apis.count("twitch") == 1  # no new sign-in
    assert fake_external_apis.calls_to("igdb")[-1].headers["Authorization"] == "Bearer test-access-token-1"


def test_a_refused_token_from_redis_is_replaced_there(client, auth_headers, fake_external_apis, monkeypatch):
    client.get("/catalog/search", params={"q": "Life is Strange", "type": "GAME"}, headers=auth_headers)
    forget_token_in_memory(monkeypatch)
    fake_external_apis.expire_tokens()

    response = client.get("/catalog/search", params={"q": "Before the Storm", "type": "GAME"}, headers=auth_headers)

    assert response.status_code == 200
    assert fake_external_apis.count("twitch") == 2
    assert cache.get_json(igdb.TOKEN_CACHE_KEY)["access_token"] == "test-access-token-2"


def test_a_token_without_a_lifetime_is_not_kept_in_redis(client, auth_headers, fake_external_apis):
    # Both sign-ins (the first one and the one after the 401) answer without a lifetime
    fake_external_apis.respond("twitch", {"access_token": "short-lived", "token_type": "bearer"}, times=2)
    fake_external_apis.fail("igdb", status=401, times=None)  # nothing else matters for this test

    client.get("/catalog/search", params={"q": unique("game"), "type": "GAME"}, headers=auth_headers)

    assert cache.get_json(igdb.TOKEN_CACHE_KEY) is None


def test_reset_access_token_forgets_the_token_in_redis_too(client, auth_headers, fake_external_apis):
    client.get("/catalog/search", params={"q": "Life is Strange", "type": "GAME"}, headers=auth_headers)

    igdb.reset_access_token()

    assert cache.get_json(igdb.TOKEN_CACHE_KEY) is None


# ---------------------------------------------------------------- coalescing of cache misses
def run_in_threads(count: int, job) -> list:
    """Run job(db) in `count` threads at once, each with its own session. Returns the results
    (or the exceptions) in thread order."""
    results: list = [None] * count

    def worker(index):
        session = SessionLocal()
        try:
            results[index] = job(session)
        except Exception as exc:  # noqa: BLE001 - the test looks at it
            results[index] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(count)]
    for thread in threads:
        thread.start()
    return threads, results


class BlockingFake:
    """An outside call that waits until the other threads wait for it, and counts its calls."""

    def __init__(self, followers: int, answer=None, error: Exception = None):
        self.calls = 0
        self.followers = followers
        self.answer = answer
        self.error = error

    def __call__(self, *args, **kwargs):
        self.calls += 1
        wait_until(lambda: catalog_service._inflight.waiting() >= self.followers)
        if self.error is not None:
            raise self.error
        return self.answer


def test_concurrent_identical_searches_send_one_outside_call(fake_external_apis, monkeypatch):
    query = unique("coalesced")
    fake = BlockingFake(4, answer=[ExternalTitle(next(_outside_ids), query, None, None)])
    monkeypatch.setattr(tmdb, "search", fake)

    threads, results = run_in_threads(
        5, lambda session: [item.title for item in catalog_service.search_catalog(session, MediaType.MOVIE, query)]
    )
    for thread in threads:
        thread.join(timeout=10)

    assert fake.calls == 1
    assert results == [[query]] * 5


def test_a_failed_coalesced_search_fails_for_every_waiting_call(fake_external_apis, monkeypatch):
    fake = BlockingFake(2, error=ExternalServiceError("TMDB answered 500"))
    monkeypatch.setattr(tmdb, "search", fake)
    query = unique("nothing-saved")

    threads, results = run_in_threads(3, lambda session: catalog_service.search_catalog(session, MediaType.MOVIE, query))
    for thread in threads:
        thread.join(timeout=10)

    assert fake.calls == 1
    assert all(isinstance(result, catalog_service.CatalogUnavailableError) for result in results)


def test_concurrent_openings_of_one_title_send_one_outside_call(fake_external_apis, monkeypatch, db):
    movie_id = saved_title(db, MediaType.MOVIE).id  # read here: the threads must not use `db`
    fake = BlockingFake(4, answer=ExternalDetails(description="Loaded once.", genres=("Drama",)))
    monkeypatch.setattr(tmdb, "fetch_movie_details", fake)

    threads, results = run_in_threads(
        5, lambda session: catalog_service.get_title_details(session, movie_id).description
    )
    for thread in threads:
        thread.join(timeout=10)

    assert fake.calls == 1
    assert results == ["Loaded once."] * 5


def test_a_later_call_after_the_first_one_ended_is_not_coalesced(fake_external_apis, monkeypatch):
    calls = []
    monkeypatch.setattr(tmdb, "search", lambda *args: calls.append(args) or [])
    monkeypatch.setattr(config, "NEGATIVE_CACHE_TTL_SECONDS", 0)
    query = unique("twice")

    for _ in range(2):
        session = SessionLocal()
        try:
            catalog_service.search_catalog(session, MediaType.MOVIE, query)
        finally:
            session.close()

    assert len(calls) == 2
    assert catalog_service._inflight.waiting() == 0


# ---------------------------------------------------------------- TMDB outgoing limit
class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def test_every_tmdb_call_waits_for_its_turn(client, auth_headers, fake_external_apis, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(tmdb._limiter, "clock", clock.monotonic)
    monkeypatch.setattr(tmdb._limiter, "sleep", clock.sleep)
    monkeypatch.setattr(tmdb._limiter, "_next_slot", 0.0)
    monkeypatch.setattr(config, "TMDB_MAX_REQUESTS_PER_SECOND", 4)

    for text_ in (unique("a"), unique("b"), unique("c")):
        assert client.get("/catalog/search", params={"q": text_, "type": "MOVIE"}, headers=auth_headers).status_code == 200

    assert clock.sleeps == pytest.approx([1 / 4, 2 / 4])


def test_the_tmdb_limit_has_a_default():
    assert config.TMDB_MAX_REQUESTS_PER_SECOND >= 0


@pytest.mark.parametrize("value", ["-1", "-0.5"])
def test_a_negative_tmdb_rate_stops_the_start(value):
    import os
    import subprocess
    import sys
    from pathlib import Path

    env = dict(os.environ, TMDB_MAX_REQUESTS_PER_SECOND=value)
    result = subprocess.run(  # noqa: S603 - fixed command, no user input
        [sys.executable, "-c", "from app.core import config"],
        cwd=Path(__file__).resolve().parents[2] / "backend",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "TMDB_MAX_REQUESTS_PER_SECOND" in result.stderr


# ---------------------------------------------------------------- POST /library does not wait
def test_adding_to_the_library_does_not_wait_for_the_outside_service(client, auth_headers, fake_external_apis, monkeypatch, db):
    movie = saved_title(db, MediaType.MOVIE)
    release = threading.Event()

    def slow_details(external_id):
        assert release.wait(timeout=10)
        return ExternalDetails(description="Loaded after the answer.", genres=("Drama",))

    monkeypatch.setattr(tmdb, "fetch_movie_details", slow_details)

    started = time.monotonic()
    response = client.post("/library", json={"media_item_id": movie.id}, headers=auth_headers)
    elapsed = time.monotonic() - started

    assert response.status_code == 201, response.text
    assert elapsed < 5  # the details call is still blocked
    release.set()
    assert background.wait_idle(timeout=10)
    db.expire_all()
    assert db.get(MediaItem, movie.id).description == "Loaded after the answer."


def test_the_stats_show_the_genres_that_were_loaded_after_the_answer(client, auth_headers, fake_external_apis, monkeypatch, db):
    movie = saved_title(db, MediaType.MOVIE)
    monkeypatch.setattr(
        tmdb, "fetch_movie_details", lambda external_id: ExternalDetails(description=None, genres=("Western",))
    )
    client.get("/stats", headers=auth_headers)  # fills the stats cache before the add

    client.post("/library", json={"media_item_id": movie.id}, headers=auth_headers)
    assert background.wait_idle(timeout=10)

    breakdown = {row["genre"]: row["count"] for row in client.get("/stats", headers=auth_headers).json()["genre_breakdown"]}
    assert breakdown.get("Western") == 1


def test_a_synced_title_schedules_no_job(client, auth_headers, fake_external_apis, monkeypatch, db):
    movie = saved_title(db, MediaType.MOVIE)
    movie.last_synced = utc_now()
    db.commit()
    submitted = []
    monkeypatch.setattr(background, "submit_once", lambda key, *args: submitted.append(key) or True)

    assert client.post("/library", json={"media_item_id": movie.id}, headers=auth_headers).status_code == 201
    assert submitted == []


# ---------------------------------------------------------------- trigram index
def test_the_saved_title_search_has_a_trigram_index(db):
    row = db.execute(
        text("SELECT indexdef FROM pg_indexes WHERE tablename = 'media_items' AND indexname = 'ix_media_items_title_trgm'")
    ).scalar()
    assert row is not None
    assert "gin" in row.lower() and "gin_trgm_ops" in row
