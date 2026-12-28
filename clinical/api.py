"""Web API for the UI and researchers. It has no endpoint that returns a patient."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .badinputs import RESULTS, run_demo
from .guard import MIN_COUNT
from .limits import Limits, Protection
from .pipeline import DATABASE
from .query import Comparison, Question, SafeCounter, load_json

FRONTEND = Path(__file__).parent.parent / "frontend"


def create_app(out: Path, private: Path, frontend: Path = FRONTEND, *, hosted: bool = False,
               limits: Limits = Limits()) -> FastAPI:
    """`hosted` is the public demo: secure cookies, the proxy's client address, and no /docs page."""
    counter = SafeCounter(out / DATABASE, private / "question_history.jsonl")
    report = load_json(out / "quality_report.json")
    # Asked once at the start, so later questions cannot block it.
    research = counter.research_question()

    @asynccontextmanager
    async def lifespan(_app):
        yield
        counter.close()

    app = FastAPI(title="CohortLens", version=__version__, lifespan=lifespan,
                  docs_url=None if hosted else "/docs", redoc_url=None, openapi_url=None if hosted else "/openapi.json")
    app.add_middleware(Protection, limits=limits, behind_proxy=hosted)
    provenance = report.get("provenance", {})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        # FastAPI's default detail includes the input and caller-defined field names.
        return JSONResponse(status_code=422, content={
            "detail": [{"msg": "Check filters, numeric ranges and required fields."}]
        })

    @app.get("/api/health")
    def health():
        return {"status": "ok", "dataset_ready": True}

    @app.get("/api/summary")
    def summary():
        return {"patients": report["patients"], "tables": report["tables"]}

    @app.get("/api/quality")
    def quality():
        return {"rules": report["rules"]}

    @app.get("/api/meta")
    def meta():
        """What is being shown, and the privacy policy in force."""
        return {"version": __version__, "dataset": provenance.get("dataset", "Local dataset"), "hosted_demo": hosted,
                "policy": {"min_count": MIN_COUNT, "max_groups": counter.guard.max_groups,
                           "groups_left": max(0, counter.guard.max_groups - len(counter.guard.answered)),
                           "session_per_minute": limits.session_per_minute, "session_per_day": limits.session_per_day}}

    @app.get("/api/provenance")
    def get_provenance():
        return provenance

    @app.get("/api/catalog")
    def catalog(kind: Literal["diagnosis", "drug", "lab"], q: str = Query("", max_length=80)):
        return {"items": counter.catalog(kind, q)}

    @app.get("/api/research-question")
    def research_question():
        return research

    @app.post("/api/count")
    def count(question: Question):
        return counter.count(question)

    @app.post("/api/compare")
    def compare(comparison: Comparison):
        return counter.compare(comparison)

    @app.get("/api/bad-inputs")
    def bad_inputs():
        saved = out / RESULTS
        return {"cases": load_json(saved)["cases"] if saved.exists() else run_demo(out, log=lambda *_: None)}

    if hosted or (frontend / "index.html").exists():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    else:
        @app.get("/", include_in_schema=False)
        def home():
            return RedirectResponse("/docs")
    return app
