from contracts import Goal, IdeaInput, Profile
from validators_svc.questions import questions_for


def profile(hours: float) -> Profile:
    return Profile(
        user_id="u",
        skills=["python", "react"],
        hours_per_week=hours,
        weeks_available=10,
        team_size=1,
        goal=Goal.PORTFOLIO,
    )


def idea(text: str) -> IdeaInput:
    return IdeaInput(idea_id="i", version=1, title="Study helper", text=text)


def test_asks_platform_only_when_the_answer_flips_feasibility() -> None:
    # web: 60 base + 40 = 100 h; mobile: (60 + 60) * 1.2 (missing mobile skill) = 144 h
    q = questions_for(idea("A tool that helps students plan revision."), profile(12))  # 120 h available
    assert [x.question_id for x in q] == ["platform"]
    opts = {o.value: o for o in q[0].options}
    assert opts["web"].feasibility_pass and not opts["mobile"].feasibility_pass
    assert "120 available hours" in q[0].reason


def test_no_question_when_every_answer_gives_the_same_result() -> None:
    assert questions_for(idea("A tool that helps students plan revision."), profile(40)) == []  # both fit
    assert questions_for(idea("A tool that helps students plan revision."), profile(5)) == []  # neither fits


def test_no_question_when_the_text_already_answers_it() -> None:
    assert questions_for(idea("A web app that helps students plan revision."), profile(12)) == []


def test_ml_question() -> None:
    q = questions_for(idea("A website that recommends study topics using AI."), profile(20))  # 200 h
    assert [x.question_id for x in q] == ["ml"]
    assert {o.value: o.feasibility_pass for o in q[0].options} == {"api": True, "train": False}


def test_option_texts_are_costed_as_intended() -> None:
    from validators_svc.features import estimate_hours

    q = questions_for(idea("A website that recommends study topics using AI."), profile(20))
    for o in q[0].options:
        _, comps, _ = estimate_hours(
            idea("A website that recommends study topics using AI. " + o.append_text), profile(20)
        )
        assert ("model training" in comps) == (o.value == "train")
        assert "llm integration" in comps or o.value == "train"
