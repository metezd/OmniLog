"""The frontend learns whether a review goes to OpenAI, so it shows the notice only then (#416, US-14)."""
import pytest

from app.core import config

URL = "/reviews/spoiler-check"


@pytest.mark.parametrize(
    ("key", "provider", "uses_openai"),
    [
        ("test-key", "openai", True),
        ("", "openai", False),
        ("test-key", "local", False),
        ("", "local", False),
    ],
)
def test_the_answer_follows_the_key_and_the_provider(client, auth_headers, monkeypatch, key, provider, uses_openai):
    monkeypatch.setattr(config, "OPENAI_API_KEY", key)
    monkeypatch.setattr(config, "SPOILER_PROVIDER", provider)

    response = client.get(URL, headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"uses_openai": uses_openai}


def test_the_answer_needs_a_token(client):
    assert client.get(URL).status_code == 401
