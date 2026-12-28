"""Privacy: can any set of answers be combined to describe fewer than 10 people?"""
import itertools
import random

import pytest

from clinical.badinputs import TODAY, make_folder
from clinical.guard import MIN_COUNT, DisclosureGuard
from clinical.pipeline import DATABASE, run
from clinical.query import RESEARCH_STEPS, Comparison, HistoryDamaged, Lab, Question, SafeCounter

PEOPLE = frozenset(f"p{i:03d}" for i in range(100))


def group(*ranges):
    return frozenset(f"p{i:03d}" for low, high in ranges for i in range(low, high))


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    base = tmp_path_factory.mktemp("guard")
    make_folder(base / "data")
    run(base / "data", base / "out", base / "private", TODAY, log=lambda *_: None)
    return base / "out" / DATABASE


@pytest.fixture
def counter(database):
    c = SafeCounter(database)
    yield c
    c.close()


def ask(guard, g):
    reason = guard.refusal([g])
    if reason is None:
        guard.record(g)
    return reason


@pytest.mark.parametrize("size, reason", [(0, "SMALL_COUNT"), (9, "SMALL_COUNT"), (10, None), (90, None),
                                          (91, "TOO_CLOSE_TO_EARLIER_QUERY"), (99, "TOO_CLOSE_TO_EARLIER_QUERY"), (100, None)])
def test_limits_are_exact(size, reason):
    """Too few people inside a group, or too few left outside it."""
    assert DisclosureGuard(PEOPLE).refusal([group((0, size))]) == reason


def test_three_answers_that_no_pair_check_would_catch():
    guard = DisclosureGuard(PEOPLE)
    a, b = group((0, 40)), group((40, 95))  # everyone minus both leaves 5 people
    assert ask(guard, a) is None
    assert all(len(b ^ old) >= MIN_COUNT for old in guard.answered)
    assert ask(guard, b) == "COMBINATION_RISK"


def test_four_answers_with_overlaps():
    guard = DisclosureGuard(PEOPLE)
    assert ask(guard, group((0, 50))) is None
    assert ask(guard, group((30, 80))) is None
    assert ask(guard, group((0, 30), (50, 80))) is None  # now 30..49 is known: (50 + 50 - 60) / 2 = 20 people, which is fine
    guard = DisclosureGuard(PEOPLE)
    for g in (group((0, 50)), group((43, 93))):
        assert ask(guard, g) is None
    assert ask(guard, group((0, 43), (50, 93))) == "COMBINATION_RISK"  # (50 + 50 - 86) / 2 = 7 people


def test_a_refused_question_is_not_remembered():
    guard = DisclosureGuard(PEOPLE)
    before = len(guard.answered)
    ask(guard, group((0, 95)))
    assert len(guard.answered) == before


def test_question_budget():
    guard = DisclosureGuard(PEOPLE, max_groups=2)
    assert ask(guard, group((0, 50))) is None
    assert ask(guard, group((0, 20), (60, 80))) == "QUESTION_BUDGET_SPENT"
    assert ask(guard, group((0, 50))) is None  # an old question can always be asked again


@pytest.mark.parametrize("seed", range(6))
def test_no_simple_combination_ever_gives_a_small_group(seed):
    """Attack the guard with random questions, then try every sum and difference of up to three answers."""
    rng, guard = random.Random(seed), DisclosureGuard(PEOPLE)
    for _ in range(60):
        low = rng.randrange(0, 90)
        ask(guard, group((low, rng.randrange(low + 1, 101))))
    signed = [[(p in g) * sign for p in sorted(PEOPLE)] for g in guard.answered for sign in (1, -1)]
    for size in (1, 2, 3):
        for combo in itertools.combinations(signed, size):
            total = [sum(v) for v in zip(*combo)]
            if set(total) == {0, 1}:
                assert sum(total) >= MIN_COUNT


def test_history_survives_a_restart_for_combinations(database, tmp_path):
    diabetes = {"diagnoses": ["44054006"]}
    first = SafeCounter(database, tmp_path / "h.jsonl")
    assert first.count(Question(**diabetes, sex="F"))["status"] == "ok"
    first.close()
    second = SafeCounter(database, tmp_path / "h.jsonl")
    men = Question(**diabetes, sex="M", labs=[Lab(code="29463-7", op=">", value=0)])
    assert second.count(men)["reason"] == "COMBINATION_RISK"
    second.close()


def test_history_written_before_the_answer(database, tmp_path):
    """If the question cannot be remembered, it must not be answered."""
    blocked = tmp_path / "folder"
    blocked.mkdir()
    counter = SafeCounter(database, blocked / "h.jsonl")
    (blocked / "h.jsonl").mkdir()  # writing to it now fails
    with pytest.raises(OSError):
        counter.count(Question(sex="F"))
    assert len(counter.guard.answered) == 1
    counter.close()


def test_half_written_line_is_skipped_but_damage_stops_the_server(database, tmp_path):
    history = tmp_path / "h.jsonl"
    history.write_bytes(b'{"sex":"F"}\n{"diagn')  # the machine lost power during a write
    counter = SafeCounter(database, history)
    assert len(counter.guard.answered) == 2
    assert counter.count(Question(diagnoses=["44054006"], drugs=["metformin"]))["status"] == "ok"
    assert counter.count(RESEARCH_STEPS[-1][1])["status"] == "ok"
    counter.close()
    assert all(Question.model_validate_json(line) for line in history.read_bytes().splitlines())
    history.write_bytes(b"not json\n")
    with pytest.raises(HistoryDamaged):
        SafeCounter(database, history)


def test_two_servers_share_one_history(database, tmp_path):
    a, b = (SafeCounter(database, tmp_path / "h.jsonl") for _ in range(2))
    assert a.count(RESEARCH_STEPS[-1][1])["status"] == "ok"
    near = RESEARCH_STEPS[-1][1].model_copy(update={"labs": [Lab(code="4548-4", op=">", value=6.2, when="after_first_drug")]})
    assert b.count(near)["reason"] == "TOO_CLOSE_TO_EARLIER_QUERY"
    a.close(), b.close()


def test_comparison_shows_all_parts_or_none(counter):
    ok = counter.compare(Comparison(question=Question(diagnoses=["44054006"]), by="sex"))
    assert ok["status"] == "ok" and sum(p["count"] for p in ok["parts"]) == ok["count"]
    before = len(counter.guard.answered)
    no = counter.compare(Comparison(question=RESEARCH_STEPS[-1][1], by="sex"))  # 12 patients: 6 and 6
    assert (no["status"], no["count"], no["parts"], no["reason"]) == ("refused", None, [], "SMALL_COUNT")
    assert len(counter.guard.answered) == before
    with pytest.raises(ValueError):
        Comparison(question=Question(sex="F"), by="sex")
    with pytest.raises(ValueError):
        Comparison(question=Question(sex="F"), by="age_band")


@pytest.mark.parametrize("text", ["metformin') OR true --", "'; DROP TABLE patients; --", "%", "\x00", "🙂", "metformin\n"])
def test_hostile_text_is_only_text(counter, text):
    for q in (Question(drugs=[text]), Question(diagnoses=[text]), Question(labs=[Lab(code=text, op=">", value=0)])):
        result = counter.count(q)
        assert result["count"] in (None, 30)  # 30 only for metformin with a stray line end
        assert result["count"] is None or text.strip() == "metformin"
    counter.catalog("drug", text)
    assert counter.count(Question(drugs=["metformin"]))["count"] == 30


def test_catalog_hides_rare_items_and_exact_order(counter):
    names = {i["name"] for kind in ("diagnosis", "drug", "lab") for i in counter.catalog(kind)}
    assert "Protein [Mass/volume] in Serum or Plasma" not in names  # one patient has it
    assert counter.catalog("lab", "Body")[0]["name"] == "Body Weight"
