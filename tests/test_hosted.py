"""The public server: limits, headers, and what happens when its disk is cleared."""
import re

import pytest
from fastapi.testclient import TestClient

from clinical.api import create_app
from clinical.hosted import prepare
from clinical.limits import Limits
from clinical.pipeline import DATABASE

DIABETES = {"diagnoses": ["44054006"]}


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    path = tmp_path_factory.mktemp("hosted")
    prepare(path, log=lambda *_: None)
    return path


def client(home, tmp_path, **limits):
    return TestClient(create_app(home / "out", tmp_path, hosted=True, limits=Limits(**limits)), base_url="https://testserver")


def test_every_get_endpoint_is_free_of_identifiers(home, tmp_path):
    """Searches every reply for raw IDs, made-up patient IDs, dates of service and server paths."""
    with client(home, tmp_path) as api:
        paths = ["health", "meta", "summary", "quality", "provenance", "research-question", "bad-inputs",
                 *(f"catalog?kind={kind}" for kind in ("diagnosis", "drug", "lab"))]
        for path in paths:
            reply = api.get(f"/api/{path}")
            assert reply.status_code == 200, path
            assert not re.search(r"\b[PENASDX]-[0-9a-f]{16}\b|demo-patient|Invented0|900-\d\d-|Nowhere Road|pseudonym|[A-Z]:\\|/tmp/", reply.text), path


def test_no_documentation_or_private_files(home, tmp_path):
    with client(home, tmp_path) as api:
        for path in ("/docs", "/redoc", "/openapi.json", "/private/pseudonym.key", "/out/research.duckdb", "/..%2fprivate%2fpseudonym.key"):
            assert api.get(path).status_code == 404, path


def test_headers_and_cookie(home, tmp_path):
    with client(home, tmp_path) as api:
        reply = api.get("/api/meta")
        assert reply.headers["x-frame-options"] == "DENY" and reply.headers["cache-control"] == "no-store"
        cookie = reply.headers["set-cookie"]
        assert all(word in cookie for word in ("HttpOnly", "SameSite=Strict", "Secure"))
        assert "set-cookie" not in api.get("/api/meta").headers  # the session is kept


def test_session_limit_then_address_limit(home, tmp_path):
    with client(home, tmp_path, session_per_minute=3, address_per_minute=5) as api:
        api.get("/api/meta")
        codes = [api.post("/api/count", json=DIABETES).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        assert int(api.post("/api/count", json=DIABETES).headers["retry-after"]) >= 1
        api.cookies.clear()  # a new session does not reset the address limit
        assert api.post("/api/count", json=DIABETES).status_code == 200
        api.cookies.clear()
        assert api.post("/api/count", json=DIABETES).status_code == 200
        api.cookies.clear()
        assert api.post("/api/count", json=DIABETES).status_code == 429
        assert api.get("/api/health").status_code == 200  # the host's health check is never limited


def test_changing_the_claimed_address_meets_the_shared_limit(home, tmp_path):
    with client(home, tmp_path, everyone_per_minute=4) as api:
        codes = []
        for i in range(5):
            api.cookies.clear()
            codes.append(api.post("/api/count", json=DIABETES, headers={"x-forwarded-for": f"10.0.0.{i}"}).status_code)
        assert codes == [200] * 4 + [429]


def test_bad_requests(home, tmp_path):
    with client(home, tmp_path) as api:
        assert api.post("/api/count", content=b"x" * 20_000).status_code == 413
        for body in ({**DIABETES, "patient_id": "P-1"}, {"diagnoses": ["x" * 500]}, {"diagnoses": [""]},
                     {"drugs": ["metformin"], "age": {"min": 60, "max": 20}}, {"labs": [{"code": "a", "op": ">", "value": 1e300}]}):
            reply = api.post("/api/count", json=body)
            assert reply.status_code == 422 and "x" * 20 not in reply.text and "P-1" not in reply.text


def test_live_demonstrations_work_on_the_demo_data(home, tmp_path):
    later = {"code": "4548-4", "op": ">", "when": "after_first_drug"}
    base = {**DIABETES, "drugs": ["metformin"], "age": {"min": 18}}
    with client(home, tmp_path) as api:
        def ask(body):
            reply = api.post("/api/count", json=body).json()
            return reply["reason"] or "answered"
        assert ask({**base, "labs": [{**later, "value": 7}]}) == "SMALL_COUNT"
        assert ask({**base, "labs": [{**later, "value": 5.8}]}) == "TOO_CLOSE_TO_EARLIER_QUERY"
        assert ask({**DIABETES, "sex": "F"}) == "answered"
        assert ask({**DIABETES, "sex": "M", "labs": [{"code": "8480-6", "op": ">", "value": 0}]}) == "COMBINATION_RISK"
        assert api.post("/api/compare", json={"question": {**base, "labs": [{**later, "value": 5.7}]}, "by": "sex"}).json()["status"] == "ok"


def test_restart_keeps_everything_or_nothing(tmp_path):
    out, private = prepare(tmp_path, log=lambda *_: None)
    key = (private / "pseudonym.key").read_text()
    (private / "question_history.jsonl").write_text('{"sex":"F"}\n')
    prepare(tmp_path, log=lambda *_: None)
    assert (private / "pseudonym.key").read_text() == key and (private / "question_history.jsonl").exists()
    (out / DATABASE).unlink()  # the dataset is lost, so its history must not guard different patients
    prepare(tmp_path, log=lambda *_: None)
    assert (private / "pseudonym.key").read_text() != key and not (private / "question_history.jsonl").exists()
