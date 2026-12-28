"""Web API for the UI and researchers. It has no endpoint that returns a patient."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .badinputs import RESULTS, run_demo
from .pipeline import DATABASE
from .query import Question, SafeCounter, load_json

FRONTEND = Path(__file__).parent.parent / "frontend"


def create_app(out: Path, private: Path, frontend: Path = FRONTEND) -> FastAPI:
    counter = SafeCounter(out / DATABASE, private / "question_history.jsonl")
    report = load_json(out / "quality_report.json")
    # Asked once at the start, so later questions cannot block it.
    research = counter.research_question()

    @asynccontextmanager
    async def lifespan(_app):
        yield
        counter.close()

    app = FastAPI(title="Mini Clinical Data Platform", lifespan=lifespan)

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

    @app.get("/api/catalog")
    def catalog(kind: Literal["diagnosis", "drug", "lab"], q: str = Query("", max_length=80)):
        return {"items": counter.catalog(kind, q)}

    @app.get("/api/research-question")
    def research_question():
        return research

    @app.post("/api/count")
    def count(question: Question):
        return counter.count(question)

    @app.get("/api/bad-inputs")
    def bad_inputs():
        saved = out / RESULTS
        return {"cases": load_json(saved)["cases"] if saved.exists() else run_demo(out, log=lambda *_: None)}

    if (frontend / "index.html").exists():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    else:
        @app.get("/", include_in_schema=False)
        def home():
            return RedirectResponse("/docs")
    return app
