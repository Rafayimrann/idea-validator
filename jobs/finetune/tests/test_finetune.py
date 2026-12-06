"""M10t: dataset split rules, eval-set exclusion, and the comparison maths."""

import csv
import json
import random
from pathlib import Path

import pytest

from finetune.build_dataset import Example, split_by_idea, too_close, vary_profile, words
from finetune.compare import Case, Reply, did_not_help, load_cases, markdown, summarize


def ex(idea: str, dim: str) -> Example:
    return Example(
        id=f"{idea}:{dim}",
        idea_id=idea,
        card_id="card_x",
        dimension=dim,
        system="s",
        user="u",
        target={"score": 3.0, "confidence": 0.5, "evidence_ids": [], "reason": "r"},
        teacher="t",
        prompt_id="scorer_single@v3",
        rubric_ref=f"{dim}@v2",
        evidence_ids=[],
        heuristic=None,
    )


DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]


def test_split_is_by_idea_and_marks_hand_checks() -> None:
    examples = [ex(f"ft{i:04d}", d) for i in range(40) for d in DIMS]
    split_by_idea(examples, random.Random(1), 0.12, 60)
    split_of: dict[str, set[str]] = {}
    for e in examples:
        split_of.setdefault(e.idea_id, set()).add(e.split)
    assert all(len(s) == 1 for s in split_of.values())  # no idea in two splits
    test = [e for e in examples if e.split == "test"]
    assert len(test) == 60 and sum(e.hand_check for e in examples) == 60
    assert all(e.split == "test" for e in examples if e.hand_check)
    assert {e.split for e in examples} == {"train", "val", "test"}


def test_labelled_ideas_are_excluded() -> None:
    labelled = [words("Rent and bills splitter for student flats. Roommates record shared rent and utilities")]
    assert too_close("Student flat rent splitter", "roommates record shared rent, utilities and bills", labelled)
    assert not too_close("Piano trainer", "MIDI keyboard practice with scoring", labelled)


def test_profile_variation_stays_in_bounds() -> None:
    rng = random.Random(3)
    base = {"skills": ["python"], "hours_per_week": 30, "weeks_available": 28, "team_size": 4, "goal": "portfolio"}
    for _ in range(50):
        p = vary_profile(base, rng)
        assert 2 <= p["hours_per_week"] <= 40 and 2 <= p["weeks_available"] <= 30 and 1 <= p["team_size"] <= 4


def test_hand_corrections_become_gold(tmp_path: Path) -> None:
    rows = [ex("ft0001", "risk"), ex("ft0001", "learning")]
    with (tmp_path / "test.jsonl").open("w") as f:
        for e in rows:
            e.heuristic = {"score": 2.0}
            f.write(json.dumps(e.chat()) + "\n")
    with (tmp_path / "hand_check.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["example_id", "ok_y_n", "corrected_score"])
        w.writerow(["ft0001:risk", "n", "1.5"])
        w.writerow(["ft0001:learning", "y", ""])
    cases = load_cases(tmp_path)
    assert [(c.gold, c.gold_from, c.heuristic) for c in cases] == [(1.5, "hand", 2.0), (3.0, "teacher", 2.0)]


def case(i: int, dim: str, gold: float, **replies: Reply) -> Case:
    return Case(f"c{i}", dim, "s", "u", [], gold, gold, "teacher", None, dict(replies))


def test_summary_and_where_finetuning_did_not_help() -> None:
    cases = [
        case(1, "risk", 3.0, finetuned=Reply(3.0), heuristic=Reply(2.0)),
        case(2, "risk", 4.0, finetuned=Reply(2.0), heuristic=Reply(3.5)),  # heuristic closer
        case(3, "learning", 2.0, finetuned=Reply(None, error="bad json"), heuristic=Reply(2.0)),
        case(4, "learning", 2.0, finetuned=Reply(4.0, fallback=True), heuristic=Reply(2.0)),  # not counted
    ]
    s = summarize(cases, "finetuned")
    assert (s["asked"], s["usable"], s["fell_back"], s["mae"]) == (3, 2, 1, 1.0)
    assert s["mae_by_dimension"]["risk"] == 1.0 and s["mae_by_dimension"]["learning"] is None
    worse = did_not_help(cases)
    assert [(r["id"], r["better"], r["gap"]) for r in worse] == [("c2", "heuristic", 1.5)]
    report = {
        "n": 4,
        "gold_from_hand": 0,
        "data": "d",
        "did_not_help": worse,
        "summary": {"finetuned": s, "heuristic": summarize(cases, "heuristic")},
    }
    md = markdown(report)
    assert "| finetuned | 2/3 | 1.0 |" in md and "Where fine-tuning did not help" in md and "`c2`" in md


async def test_batch_teacher_one_call_per_idea_cached_and_checked(tmp_path: Path) -> None:
    from typing import Any

    from contracts import Dimension, LLMResponse
    from finetune.build_dataset import Teacher

    class Tools:
        calls = 0

        async def llm(self, system: str, user: str, **kw: Any) -> LLMResponse:
            Tools.calls += 1
            scores = [
                {
                    "dimension": d.value,
                    "score": 3.3,
                    "confidence": 0.93,
                    "evidence_ids": ["card_aa#c0", "made_up#c1"],
                    "reason": " ok ",
                }
                for d in Dimension
            ]
            return LLMResponse(
                text=json.dumps({"scores": scores}), model="m", tokens_in=1, tokens_out=1, cost_usd=0, latency_ms=1
            )

    t = Teacher("groq", Tools(), tmp_path / "cache.jsonl", None)  # type: ignore[arg-type]
    got = await t.label_all("s", "u", ["card_aa#c0"])
    assert got is not None and Tools.calls == 1
    targets, model = got
    assert set(targets) == {d.value for d in Dimension} and model == "m"
    assert targets["risk"] == {"score": 3.5, "confidence": 0.93, "evidence_ids": ["card_aa#c0"], "reason": "ok"}
    again = Teacher("groq", Tools(), tmp_path / "cache.jsonl", None)  # type: ignore[arg-type]
    assert await again.label_all("s", "u", ["card_aa#c0"]) == got and Tools.calls == 1  # served from the cache


async def test_per_minute_limit_waits_but_daily_limit_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    from finetune import build_dataset as bd
    from svc_common.http import ServiceError

    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    monkeypatch.setattr(bd.asyncio, "sleep", fake_sleep)
    tpm = ServiceError("tools", 503, "model API 429: Rate limit reached ... tokens per minute (TPM): Limit 8000")
    tpd = ServiceError("tools", 503, "model API 429: Rate limit reached ... tokens per day (TPD): Limit 200000")
    assert await bd.per_minute_wait(tpm, 0) is True and slept == [60]
    assert await bd.per_minute_wait(tpd, 0) is False
    assert await bd.per_minute_wait(tpm, bd.PER_MINUTE_WAITS) is False
