"""The public demo server. It makes its own invented patients, so no dataset is ever uploaded.

The dataset, the secret key and the question history live in one folder and are only ever made together.
If a free host clears its disk on restart, the history is lost, but so are the patients it protected:
the next start invents new ones. If the disk is kept, all three are kept.
"""
import os
import secrets
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from .badinputs import run_demo
from .pipeline import DATABASE, run
from .query import SafeCounter
from .sample import LABEL, LAST_DAY, make_sample


class SelfTestFailed(RuntimeError):
    """The pipeline and the known right answer disagree, so the demo must not start."""


def prepare(home: Path, log=print) -> tuple[Path, Path]:
    """Return the dataset and private folders, making both if the dataset is missing."""
    out, private = home / "out", home / "private"
    if (out / DATABASE).exists() and (private / "pseudonym.key").exists():
        log("Using the demo dataset already on disk, with its question history")
        return out, private
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(private, ignore_errors=True)
    # A half-made dataset is never kept: everything is built in `draft`, then moved in one step.
    draft = home / "draft"
    shutil.rmtree(draft, ignore_errors=True)
    with tempfile.TemporaryDirectory() as raw:
        truth = make_sample(Path(raw), seed=secrets.randbits(64))
        report = run(Path(raw), draft, private, today=LAST_DAY + timedelta(days=180), log=lambda *_: None, label=LABEL)
    counter = SafeCounter(draft / DATABASE)
    answer = counter.research_question()["count"]
    counter.close()
    removed = {}
    for rule in report["rules"]:
        if rule["action"] == "removed":
            removed[rule["rule"]] = removed.get(rule["rule"], 0) + rule["rows"]
    if answer != truth.answer or removed != truth.removed:
        raise SelfTestFailed(f"Expected {truth.answer} and {truth.removed}, got {answer} and {removed}")
    log(f"Demo dataset ready: {report['patients']} invented patients. Answer {answer} matches the known answer")
    failed = [c["name"] for c in run_demo(draft, log=lambda *_: None) if not c["passed"]]
    if failed:
        raise SelfTestFailed(f"Bad input tests failed: {failed}")
    draft.replace(out)
    return out, private


def serve() -> None:
    import uvicorn

    from .api import create_app
    os.environ.setdefault("CLINICAL_MEMORY_LIMIT", "200MB")
    out, private = prepare(Path(os.environ.get("CLINICAL_HOME", "hosted")))
    # One worker, because the question history has one owner.
    uvicorn.run(create_app(out, private, hosted=True), host="0.0.0.0", port=int(os.environ.get("PORT", "8000")),
                workers=1, server_header=False, access_log=False)
