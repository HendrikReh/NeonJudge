"""Server-side blinding: no identity side channels before reveal, no grading after reveal (NeonJudge-xn1.3)."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db
from app.db.models import LLMResponse
from app.main import app

HIDDEN_FIELDS = (
    "model_id",
    "model_provider",
    "prompt_mode",
    "board_rep",
    "framing_mode",
    "tokens_per_sec",
    "cost_usd",
    "latency_ms",
    "response_id",
    "rendered_prompt_text",
    "rendered_image_url",
    "thinking_trace",
)


def _client_and_db(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'blind.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestSession


def _seed(tmp_path, reveal_policy="per_position", blind_mode=True):
    client, TestSession = _client_and_db(tmp_path)
    bm_id = client.post("/api/seed-demo").json()["benchmark_id"]

    # Give every response the side channels a real run produces.
    with TestSession() as db:
        for resp in db.query(LLMResponse).all():
            resp.thinking_trace = "<reasoning only a thinking model emits>"
            resp.rendered_image_path = "/tmp/renders/board_123.png"
            resp.error_message = "Anthropic API key is not configured."
        db.commit()

    sess_id = client.post(
        "/api/reviews/sessions",
        json={"benchmark_id": bm_id, "name": "S", "blind_mode": blind_mode, "reveal_policy": reveal_policy},
    ).json()["id"]
    return client, sess_id


def _items(client, sess_id):
    return client.get(f"/api/reviews/sessions/{sess_id}").json()["items"]


def test_unrevealed_reviews_carry_no_identity_side_channels(tmp_path):
    client, sess_id = _seed(tmp_path)
    block = _items(client, sess_id)[0]
    assert block["revealed"] is False
    for rev in block["reviews"]:
        for field in HIDDEN_FIELDS:
            assert rev[field] is None, field
        # Reviewer still learns that the call failed, but not which provider failed.
        assert rev["error_message"] == "Provider error (details hidden until reveal)."

    client.post(f"/api/reviews/sessions/{sess_id}/items/{block['item']['id']}/reveal")
    revealed = _items(client, sess_id)[0]
    assert revealed["revealed"] is True
    for rev in revealed["reviews"]:
        assert rev["model_id"]
        assert rev["response_id"]
        assert "SYSTEM:" in rev["rendered_prompt_text"]
        assert rev["rendered_image_url"] == "/api/experiments/renders/board_123.png"
        assert rev["thinking_trace"]
        assert rev["error_message"] == "Anthropic API key is not configured."


def test_patch_response_is_also_blinded(tmp_path):
    client, sess_id = _seed(tmp_path)
    rev = _items(client, sess_id)[0]["reviews"][0]
    patched = client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"}).json()
    for field in HIDDEN_FIELDS:
        assert patched[field] is None, field


def test_grading_locks_after_per_position_reveal(tmp_path):
    client, sess_id = _seed(tmp_path)
    block = _items(client, sess_id)[0]
    rid = block["reviews"][0]["review_id"]
    item_id = block["item"]["id"]
    fm_id = client.get(f"/api/reviews/sessions/{sess_id}").json()["failure_modes"][0]["id"]

    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "fail"}).status_code == 200
    client.post(f"/api/reviews/sessions/{sess_id}/items/{item_id}/reveal")

    for payload in ({"verdict": "pass"}, {"verdict": ""}, {"checked_concepts": ["c1"]}, {"rank_order": 1}):
        r = client.patch(f"/api/reviews/{rid}", json=payload)
        assert r.status_code == 409, payload
    ranked = client.post(
        f"/api/reviews/sessions/{sess_id}/items/{item_id}/rank",
        json={"rankings": [{"review_id": rid, "rank_order": 1}]},
    )
    assert ranked.status_code == 409

    # Error-analysis fields stay editable for open/axial coding after reveal.
    ok = client.patch(
        f"/api/reviews/{rid}",
        json={"open_coding_note": "post-reveal note", "failure_mode_ids": [fm_id], "non_model_issue": True},
    )
    assert ok.status_code == 200
    assert ok.json()["verdict"] == "fail"

    # Unrevealed positions remain gradable.
    other = _items(client, sess_id)[1]["reviews"][0]["review_id"]
    assert client.patch(f"/api/reviews/{other}", json={"verdict": "pass"}).status_code == 200


def test_grading_locks_after_strict_blind_finalize(tmp_path):
    client, sess_id = _seed(tmp_path, reveal_policy="strict_blind")
    rid = _items(client, sess_id)[0]["reviews"][0]["review_id"]
    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "pass"}).status_code == 200
    client.post(f"/api/reviews/sessions/{sess_id}/finalize")
    assert client.patch(f"/api/reviews/{rid}", json={"verdict": "fail"}).status_code == 409


def test_unblinded_session_is_never_locked(tmp_path):
    client, sess_id = _seed(tmp_path, blind_mode=False)
    rev = _items(client, sess_id)[0]["reviews"][0]
    assert rev["model_id"]
    assert client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "pass"}).status_code == 200
    assert client.patch(f"/api/reviews/{rev['review_id']}", json={"verdict": "fail"}).status_code == 200
