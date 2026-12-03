"""Fake service dependencies for the end-to-end test (real M9 heuristics + real M11)."""

import asyncio
from datetime import UTC, datetime

from contracts import EvidenceItem, ScoreRequest, ScoreResponse, SearchRequest, SearchResponse, Verdict, VerdictRequest
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import Validators
from verdict_svc.config import EngineConfig
from verdict_svc.engine import decide

NOW = datetime(2026, 11, 1, tzinfo=UTC)


def ev(n: int, source: str) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_{n:08d}#c0",
        card_id=f"card_{n:08d}",
        card_name=f"P{n}",
        quote="students overspend",
        source=source,
        url=f"https://example.org/{n}",
        retrieved_at=NOW,
        score=0.72,  # type: ignore[arg-type]
    )


class FakeDeps:
    """Fake search, but the real M9 heuristic scorers and the real M11 engine."""

    def __init__(self, evidence: list[EvidenceItem] | None = None, fail_search: int = 0, slow: float = 0.0) -> None:
        self.evidence = (
            evidence
            if evidence is not None
            else [ev(1, "hackernews"), ev(2, "github"), ev(3, "hackernews"), ev(4, "github")]
        )
        self.fail_search = fail_search
        self.slow = slow
        self.calls: list[str] = []
        self.validators = Validators(RubricSet.load(), None, "heuristic")
        self.cfg = EngineConfig.load()

    async def search(self, req: SearchRequest) -> SearchResponse:
        self.calls.append("search")
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.fail_search > 0:
            self.fail_search -= 1
            raise ConnectionError("kb unreachable")
        return SearchResponse(items=self.evidence, embed_model="test")

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        self.calls.append("score")
        return await self.validators.score(req)

    async def verdict(self, req: VerdictRequest) -> Verdict:
        self.calls.append("verdict")
        return decide(req, self.cfg)
