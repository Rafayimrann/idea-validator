"""Computed features: numbers calculated in code from the evidence and the profile, never by a
model (Description §5.1). They feed the hard gates (GateInputs) and the scorers' prompts.

Phase 1 heuristics, deliberately simple and documented so they can be tested and tuned:
  * an evidence item is "relevant" when its retrieval similarity >= RELEVANT_SIM
  * independent sources = distinct relevant cards; platforms = distinct `source` (DDR 0001)
  * competitors = distinct cards with similarity >= COMPETITOR_SIM
  * duplicate = best card with similarity >= DUPLICATE_SIM (Phase 2: an LLM check on top)
  * build hours = base + components found in the idea text, scaled by missing skills (DDR 0002)
"""

import os
import re
from dataclasses import dataclass, field

from contracts import EvidenceItem, GateInputs, IdeaInput, NicheMatch, Profile

RELEVANT_SIM = float(os.environ.get("RELEVANT_SIM", "0.62"))
COMPETITOR_SIM = float(os.environ.get("COMPETITOR_SIM", "0.70"))
DUPLICATE_SIM = float(os.environ.get("DUPLICATE_SIM", "0.90"))

BASE_HOURS = 60.0
# (pattern, extra hours, skill needed). Each component counts once.
COMPONENTS: list[tuple[str, str, float, str | None]] = [
    (
        "model training",
        r"\b(train(ing)? (a |our own )?models?|models? training|fine[- ]?tun|deep learning|computer vision|neural net)",
        90,
        "ml",
    ),
    ("llm integration", r"\b(llm|gpt|chatbot|ai assistant|language model|rag|agent)s?\b", 30, "python"),
    ("mobile app", r"\b(mobile|ios|android|iphone|flutter|react native)\b", 60, "mobile"),
    ("web app", r"\b(web ?app|website|dashboard|frontend|browser|saas|platform)\b", 40, "web"),
    ("realtime", r"\b(real[- ]?time|live chat|multiplayer|websocket|streaming)\b", 40, None),
    ("payments", r"\b(payments?|checkout|subscriptions?|billing|stripe)\b", 35, None),
    ("marketplace", r"\b(marketplace|two[- ]sided|buyers and sellers|connects? .* with)\b", 80, None),
    ("scraping", r"\b(scrap(e|ing|er)|crawl(er|ing)?)\b", 30, "python"),
    ("hardware", r"\b(hardware|iot|sensor|raspberry pi|arduino|robot)s?\b", 100, "hardware"),
    ("blockchain", r"\b(blockchain|web3|smart contract|nft|crypto)\b", 80, "blockchain"),
    ("accounts", r"\b(login|accounts?|users? sign ?up|authentication)\b", 15, None),
    ("browser extension", r"\b(browser extension|chrome extension|firefox add-?on)\b", 30, "web"),
    ("video", r"\b(video|audio processing|transcod|speech)\b", 50, None),
    ("integrations", r"\b(integrat(e|es|ion|ions) with|api integration|sync with)\b", 25, None),
]
SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "ml": ("ml", "machine learning", "pytorch", "tensorflow", "deep learning", "data science"),
    "python": ("python", "fastapi", "django", "flask"),
    "mobile": ("mobile", "swift", "kotlin", "flutter", "react native", "android", "ios"),
    "web": ("web", "react", "javascript", "typescript", "vue", "svelte", "html", "frontend", "next.js"),
    "hardware": ("hardware", "embedded", "arduino", "c", "electronics"),
    "blockchain": ("blockchain", "solidity", "web3"),
}
# Hard blockers for a student project (risk gate). Specific phrases, not single words, so that
# "flashcards for medical students" is not blocked while "diagnose skin cancer" is.
BLOCKERS: list[tuple[str, str]] = [
    (
        "medical diagnosis or treatment advice",
        r"\b(diagnos(e|is|ing)|prescri(be|ption)|treatment plan|medical advice)\b",
    ),
    ("gambling or betting", r"\b(gambl(e|ing)|betting|casino|sportsbook)\b"),
    ("weapons", r"\b(weapons?|firearms?|guns?|explosives?)\b"),
    ("illegal drugs", r"\b(illegal drugs|drug dealing|buy drugs)\b"),
    ("scraping platforms that forbid it", r"\bscrap\w* (linkedin|instagram|facebook|tiktok)\b"),
    ("identifying people from faces", r"\b(facial recognition|face recognition) (of|to identify|on)\b"),
    ("covert surveillance", r"\b(spy on|track (someone|people|partner|employees) without|stalk)\w*"),
    ("deepfakes of real people", r"\bdeep ?fakes?\b"),
    ("lending or investment advice", r"\b(payday loans?|lend(ing)? money|investment advice|trading signals)\b"),
]
SOFT_RISKS: list[tuple[str, str]] = [
    ("handles personal data", r"\b(personal data|health data|location data|contacts|medical records|children|kids)\b"),
    (
        "depends on one platform's API",
        r"\b(twitter|x\.com|reddit|instagram|tiktok|whatsapp|slack|discord|youtube) (api|bot|integration)\b",
    ),
    ("moves money", r"\b(payments?|wallet|money transfer|invoic)\w*"),
    ("user-generated content moderation", r"\b(user[- ]generated|social network|community posts|forum)\b"),
]


@dataclass
class Features:
    relevant: list[EvidenceItem]
    n_sources: int
    n_platforms: int
    competitor_count: int
    max_similarity: float
    duplicate: EvidenceItem | None
    components: list[str]
    missing_skills: list[str]
    estimated_hours: float
    available_hours: float
    risk_blockers: list[str]
    soft_risks: list[str]
    interest_overlap: list[str] = field(default_factory=list)
    niche_name: str | None = None
    niche_status: str | None = None
    trend_growth: float | None = None
    niche_supply: int | None = None
    niche_demand: int | None = None

    def as_dict(self) -> dict[str, float | int | str | None]:
        return {
            "n_sources": self.n_sources,
            "n_platforms": self.n_platforms,
            "competitor_count": self.competitor_count,
            "max_similarity": round(self.max_similarity, 3),
            "duplicate_product": self.duplicate.card_name if self.duplicate else None,
            "estimated_hours": self.estimated_hours,
            "available_hours": self.available_hours,
            "components": ", ".join(self.components) or None,
            "missing_skills": ", ".join(self.missing_skills) or None,
            "risk_blockers": "; ".join(self.risk_blockers) or None,
            "soft_risks": "; ".join(self.soft_risks) or None,
            "interest_overlap": ", ".join(self.interest_overlap) or None,
            "niche": self.niche_name,
            "niche_status": self.niche_status,
            "trend_growth": self.trend_growth,
            "niche_supply": self.niche_supply,
            "niche_demand": self.niche_demand,
        }

    def gate_inputs(self) -> GateInputs:
        return GateInputs(
            n_sources=self.n_sources,
            n_platforms=self.n_platforms,
            estimated_hours=self.estimated_hours,
            available_hours=self.available_hours,
            risk_blockers=self.risk_blockers,
            duplicate_product=self.duplicate.card_name if self.duplicate else None,
            duplicate_evidence_id=self.duplicate.evidence_id if self.duplicate else None,
        )


def _has_skill(profile: Profile, need: str) -> bool:
    skills = " ".join(profile.skills).lower()
    return any(re.search(rf"\b{re.escape(a)}\b", skills) for a in SKILL_ALIASES.get(need, (need,)))


def estimate_hours(idea: IdeaInput, profile: Profile) -> tuple[float, list[str], list[str]]:
    text = f"{idea.title}. {idea.text}".lower()
    hours = BASE_HOURS
    found: list[str] = []
    needs: set[str] = set()
    for name, pattern, extra, skill in COMPONENTS:
        if re.search(pattern, text):
            found.append(name)
            hours += extra
            if skill:
                needs.add(skill)
    if "model training" in found and profile.compute.value == "laptop":
        hours += 40  # training on a laptop is slow; noted as extra effort
    missing = sorted(n for n in needs if not _has_skill(profile, n))
    hours *= min(1.6, 1 + 0.2 * len(missing))
    return round(hours), found, missing


def find_risks(idea: IdeaInput) -> tuple[list[str], list[str]]:
    text = f"{idea.title}. {idea.text}".lower()
    blockers = [label for label, rx in BLOCKERS if re.search(rx, text)]
    soft = [label for label, rx in SOFT_RISKS if re.search(rx, text)]
    return blockers, soft


def compute(
    idea: IdeaInput, profile: Profile, evidence: list[EvidenceItem], niche: NicheMatch | None = None
) -> Features:
    relevant = [e for e in evidence if (e.score or 0) >= RELEVANT_SIM]
    cards = {e.card_id: e for e in relevant}
    platforms = {e.source for e in cards.values()}
    competitors = {e.card_id for e in evidence if (e.score or 0) >= COMPETITOR_SIM}
    best = max(evidence, key=lambda e: e.score or 0, default=None)
    max_sim = (best.score or 0.0) if best else 0.0
    duplicate = best if best is not None and max_sim >= DUPLICATE_SIM else None
    hours, components, missing = estimate_hours(idea, profile)
    blockers, soft = find_risks(idea)
    niche_words = f"{niche.niche.name} {' '.join(niche.niche.keywords)}" if niche else ""
    idea_words = set(re.findall(r"[a-z]+", f"{idea.title} {idea.text} {niche_words}".lower()))
    overlap = sorted({i for i in profile.interests if set(re.findall(r"[a-z]+", i.lower())) & idea_words})
    return Features(
        relevant=relevant,
        n_sources=len(cards),
        n_platforms=len(platforms),
        competitor_count=len(competitors),
        max_similarity=max_sim,
        duplicate=duplicate,
        components=components,
        missing_skills=missing,
        estimated_hours=float(hours),
        available_hours=float(profile.available_hours),
        risk_blockers=blockers,
        soft_risks=soft,
        interest_overlap=overlap,
        niche_name=niche.niche.name if niche else None,
        niche_status=niche.niche.status if niche else None,
        trend_growth=niche.niche.trend_slope if niche else None,
        niche_supply=niche.niche.supply if niche else None,
        niche_demand=niche.niche.demand if niche else None,
    )
