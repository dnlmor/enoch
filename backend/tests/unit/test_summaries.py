"""On-demand document summaries."""

from uuid import uuid4

from app.services.summary_service import SUMMARY_SYSTEM_PROMPT, spread
from tests.unit.test_chat_api import PAGES, ctx, upload  # noqa: F401  (fixture)


def test_spread_picks_evenly_spaced_chunks_in_reading_order():
    items = list(range(10))
    assert spread(items, 3) == [0, 3, 6]
    assert spread(items, 20) == items
    assert spread(items, 1) == [0]


def test_summary_is_created_cited_saved_and_returned(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    assert client.get(f"/api/v1/documents/{doc}/summary").status_code == 404

    llm.reply = "- Plants turn sunlight into energy [S1].\n- Roots absorb water [S1]."
    created = client.post(f"/api/v1/documents/{doc}/summary")

    assert created.status_code == 200
    body = created.json()
    assert body["summary"].startswith("- Plants turn sunlight")
    assert body["citations"][0]["filename"] == "plants.pdf"
    assert body["passages_used"] >= 1 and body["passages_total"] >= body["passages_used"]
    assert llm.calls[0][0]["content"] == SUMMARY_SYSTEM_PROMPT
    assert client.get(f"/api/v1/documents/{doc}/summary").json() == body


def test_unverifiable_summary_is_refused_and_not_saved(ctx):  # noqa: F811
    client, _, llm = ctx
    doc = upload(client, PAGES)
    llm.reply = "Plants are green and grow towards the light."  # no citation

    response = client.post(f"/api/v1/documents/{doc}/summary")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "summary_not_verified"
    assert client.get(f"/api/v1/documents/{doc}/summary").status_code == 404


def test_summary_of_unknown_document_is_not_found(ctx):  # noqa: F811
    client, _, llm = ctx
    assert client.post(f"/api/v1/documents/{uuid4()}/summary").status_code == 404
    assert llm.calls == []
