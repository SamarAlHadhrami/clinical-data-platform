"""Commands: run, ask, demo, serve, sample, host. Try: python -m clinical run --data path/to/folder"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

import duckdb
from pydantic import ValidationError

from .ingest import BadFolder
from .pipeline import DATABASE, run
from .privacy import LeakFound
from .query import HistoryDamaged, Question, SafeCounter


def print_report(report: dict) -> None:
    print(f"\n{'file':<14}{'read':>11}{'kept':>11}{'removed':>9}")
    for t in report["tables"]:
        print(f"{t['table']:<14}{t['read']:>11,}{t['kept']:>11,}{t['removed']:>9,}")
    print(f"\n{'file':<14}{'rule':<22}{'action':<9}{'rows':>10}  why")
    for r in report["rules"]:
        print(f"{r['table']:<14}{r['rule']:<22}{r['action']:<9}{r['rows']:>10,}  {r['why']}")
    print(f"\nLeak check passed: {report['identifiers_searched']:,} real names and IDs searched for, none found.")


def print_answer(database: Path) -> None:
    counter = SafeCounter(database)
    result = counter.research_question()
    counter.close()
    print(f"\n{result['question']}")
    for step in result["steps"]:
        print(f"  {step['label']:<52}{step['count'] if step['status'] == 'ok' else 'refused':>8}")
    print(f"\nANSWER: {result['count'] if result['status'] == 'ok' else result['message']}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m clinical")
    parser.add_argument("command", choices=["run", "ask", "demo", "serve", "sample", "host"])
    parser.add_argument("--data", type=Path, help="folder with the four CSV files (read by run, written by sample)")
    parser.add_argument("--out", type=Path, default=Path("out"), help="where the private dataset goes")
    parser.add_argument("--private", type=Path, default=Path("private"), help="secret key and question history")
    parser.add_argument("--today", type=date.fromisoformat, help="treat this day as today (YYYY-MM-DD)")
    parser.add_argument("--question", help="JSON question for ask, or leave out for the research question")
    parser.add_argument("--label", default="Local dataset", help="name of the dataset, shown in CohortLens")
    parser.add_argument("--seed", type=int, default=1, help="for sample: the same seed gives the same patients")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    try:
        if args.command == "run":
            if not args.data:
                parser.error("run needs --data")
            report = run(args.data, args.out, args.private, args.today, label=args.label)
            print_report(report)
            print_answer(args.out / DATABASE)
            print(f"Finished in {report['seconds']} seconds. Results are in {args.out}/")
        elif args.command == "sample":
            if not args.data:
                parser.error("sample needs --data")
            if args.data.exists() and any(args.data.iterdir()):
                parser.error(f"{args.data} is not empty")
            from .sample import make_sample
            truth = make_sample(args.data, args.seed)
            print(f"Made invented patients in {args.data}. Right answer to the research question: {truth.answer}")
        elif args.command == "host":
            from .hosted import serve
            serve()
        elif args.command == "demo":
            from .badinputs import run_demo
            cases = run_demo(args.out)
            return 0 if all(c["passed"] for c in cases) else 1
        elif not (args.out / DATABASE).exists():
            print("No dataset yet. Run this first: python -m clinical run --data <folder>")
            return 1
        elif args.command == "ask" and args.question:
            question = Question.model_validate_json(args.question)
            counter = SafeCounter(args.out / DATABASE, args.private / "question_history.jsonl")
            print(json.dumps(counter.count(question), indent=2))
        elif args.command == "ask":
            print_answer(args.out / DATABASE)
        else:
            import uvicorn
            from .api import create_app
            uvicorn.run(create_app(args.out, args.private), port=args.port)
    except (BadFolder, LeakFound, HistoryDamaged, ValidationError, duckdb.IOException) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    except PermissionError as error:
        print(f"Stopped: {error}. If the server is running, close it first.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
