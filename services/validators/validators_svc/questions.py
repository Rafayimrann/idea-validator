"""Clarifying questions (U5): ask only questions whose answer could change the result.

Each candidate question is asked only when the idea text leaves it open, and only when its
answers lead to different feasibility-gate outcomes (the estimate fits the student's hours for
one answer but not another). Questions that cannot change the verdict are never asked.
"""

import re
from dataclasses import dataclass

from contracts import IdeaInput, Profile, Question, QuestionOption
from validators_svc.features import estimate_hours


@dataclass(frozen=True)
class Candidate:
    question_id: str
    text: str
    ambiguous: re.Pattern[str]  # the idea mentions this area...
    settled: re.Pattern[str]  # ...but does not already say which option
    options: tuple[tuple[str, str, str], ...]  # (value, label, text appended to the idea)


CANDIDATES = [
    Candidate(
        "platform",
        "Will it be a web app or a mobile app?",
        re.compile(r"\b(app|application|platform|tool|service)\b", re.I),
        re.compile(r"\b(web ?app|website|browser|mobile|ios|android|iphone|cli|command line|desktop)\b", re.I),
        (
            ("web", "A web app", "Platform: a web app in the browser."),
            ("mobile", "A mobile app (iOS and Android)", "Platform: a mobile app for iOS and Android."),
        ),
    ),
    Candidate(
        "ml",
        "Does it need a model trained on your own data, or can it call an existing AI API?",
        re.compile(r"\b(ai|smart|intelligent|recommend\w*|predict\w*|classif\w*|detect\w*|personali[sz]\w*)\b", re.I),
        re.compile(r"\b(train\w*|fine[- ]?tun\w*|llm|gpt|api|openai|groq)\b", re.I),
        (
            # The appended texts are read by the hours estimator, so they state the component plainly
            # (no negations: "no model training" would still match "model training").
            ("api", "Call an existing AI API", "It calls an existing language model API for the AI part."),
            ("train", "Train our own model", "It needs model training: fine-tuning our own model on collected data."),
        ),
    ),
    Candidate(
        "payments",
        "Will users pay inside the app?",
        re.compile(r"\b(sell|selling|buy|premium|subscription|marketplace|paid|monetiz\w*|booking)\b", re.I),
        re.compile(r"\b(payments?|checkout|stripe|free of charge|no payments)\b", re.I),
        (
            ("no", "No payments in the app", "There are no payments in the app."),
            ("yes", "Yes, payments in the app", "Users pay inside the app with payments and subscriptions."),
        ),
    ),
]


def questions_for(idea: IdeaInput, profile: Profile) -> list[Question]:
    text = f"{idea.title}. {idea.text}"
    available = profile.available_hours
    out: list[Question] = []
    for c in CANDIDATES:
        if not c.ambiguous.search(text) or c.settled.search(text):
            continue
        options = []
        for value, label, append in c.options:
            hours, _, _ = estimate_hours(idea.model_copy(update={"text": f"{idea.text} {append}"}), profile)
            options.append(
                QuestionOption(
                    value=value,
                    label=label,
                    append_text=append,
                    estimated_hours=float(hours),
                    feasibility_pass=hours <= available,
                )
            )
        if len({o.feasibility_pass for o in options}) > 1:  # the answer flips the feasibility gate
            hours_list = ", ".join(f"{o.label}: about {o.estimated_hours:.0f} h" for o in options)
            out.append(
                Question(
                    question_id=c.question_id,
                    text=c.text,
                    reason=f"Your answer changes whether it fits your {available:.0f} available hours ({hours_list}).",
                    options=options,
                )
            )
    return out
