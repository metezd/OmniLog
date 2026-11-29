"""Small library reads for pages that check a few titles (#453).

`GET /library/ids` answers only `{id, media_item_id}` for the membership checks of the search and
recommendation pages, and `GET /library?media_item_id=` (#418) answers the one entry of a title
page. Both read only the data of the logged-in user: the entries of other users are left out, so
the answer is an empty list and never 404.
"""
import pytest

from app.models.entities import MediaItem, MediaType, UserLibrary
from helpers import add_to_library, create_media, new_credentials, register_and_login, unique


# ---------------------------------------------------------------- GET /library/ids
def test_ids_lists_every_entry_oldest_first_without_the_media_item(client, auth_headers):
    first = create_media(client, auth_headers)
    second = create_media(client, auth_headers)
    entry_one = add_to_library(client, auth_headers, first["id"])
    entry_two = add_to_library(client, auth_headers, second["id"])

    response = client.get("/library/ids", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == [
        {"id": entry_one["id"], "media_item_id": first["id"]},
        {"id": entry_two["id"], "media_item_id": second["id"]},
    ]


def test_ids_of_an_empty_library_is_an_empty_list(client, auth_headers):
    response = client.get("/library/ids", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []


def test_ids_filtered_by_titles_returns_only_the_owned_ones(client, auth_headers):
    """The search page sends the ids of its results. A title outside the library is left out."""
    owned = create_media(client, auth_headers)
    not_owned = create_media(client, auth_headers)
    other_owned = create_media(client, auth_headers)
    entry = add_to_library(client, auth_headers, owned["id"])
    add_to_library(client, auth_headers, other_owned["id"])

    response = client.get(
        "/library/ids",
        params={"media_item_id": [owned["id"], not_owned["id"]]},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == [{"id": entry["id"], "media_item_id": owned["id"]}]


def test_ids_has_no_paging_limit(client, db, auth_headers):
    """GET /library sends 200 entries by default. The ids must not stop there (#453)."""
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]
    items = [MediaItem(title=unique("ids"), media_type=MediaType.GAME) for _ in range(205)]
    db.add_all(items)
    db.flush()
    db.add_all(UserLibrary(user_id=user_id, media_item_id=item.id) for item in items)
    db.commit()

    everything = client.get("/library/ids", headers=auth_headers).json()
    last = client.get("/library/ids", params={"media_item_id": items[-1].id}, headers=auth_headers).json()

    assert [row["media_item_id"] for row in everything] == [item.id for item in items]
    assert [row["media_item_id"] for row in last] == [items[-1].id]


def test_ids_never_shows_the_entries_of_another_user(client, auth_headers):
    other_headers = register_and_login(client, new_credentials())
    media = create_media(client, auth_headers)
    add_to_library(client, other_headers, media["id"])

    unfiltered = client.get("/library/ids", headers=auth_headers)
    filtered = client.get("/library/ids", params={"media_item_id": media["id"]}, headers=auth_headers)

    assert unfiltered.status_code == 200 and unfiltered.json() == []
    assert filtered.status_code == 200 and filtered.json() == []


def test_ids_is_not_taken_for_an_entry_id(client, auth_headers, library_entry):
    """`/library/ids` is its own route: `ids` is not read as `{entry_id}` of another route."""
    assert client.get("/library/ids/review", headers=auth_headers).status_code in (404, 422)
    assert client.patch("/library/ids", json={}, headers=auth_headers).status_code == 422


def test_ids_without_a_token_returns_401(client):
    assert client.get("/library/ids").status_code == 401
    assert client.get("/library/ids", params={"media_item_id": 1}).status_code == 401


@pytest.mark.parametrize("value", [0, -1, 2**31, "abc"])
def test_ids_with_a_wrong_id_returns_422(client, auth_headers, value):
    response = client.get("/library/ids", params={"media_item_id": value}, headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][:2] == ["query", "media_item_id"]


def test_ids_with_more_than_100_titles_returns_422(client, auth_headers):
    allowed = client.get("/library/ids", params={"media_item_id": list(range(1, 101))}, headers=auth_headers)
    too_many = client.get("/library/ids", params={"media_item_id": list(range(1, 102))}, headers=auth_headers)

    assert allowed.status_code == 200
    assert too_many.status_code == 422


def test_ids_reads_only_the_two_columns(client, auth_headers):
    """One query for the user, one for the ids: no media item, no genres."""
    from sqlalchemy import event

    from app.core.database import engine

    for _ in range(3):
        add_to_library(client, auth_headers, create_media(client, auth_headers)["id"])
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get("/library/ids", headers=auth_headers)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert response.status_code == 200 and len(response.json()) == 3
    library_queries = [s for s in statements if "user_libraries" in s]
    assert len(library_queries) == 1
    assert "media_items" not in library_queries[0]


# ---------------------------------------------------------------- GET /library?media_item_id= (#418)
def test_entry_of_one_title_without_a_token_returns_401(client):
    assert client.get("/library", params={"media_item_id": 1}).status_code == 401


def test_entry_of_a_title_that_does_not_exist_is_an_empty_list(client, auth_headers):
    """A title id that is not in the catalog is not an error: the title is not in the library."""
    response = client.get("/library", params={"media_item_id": 2**31 - 1}, headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []
