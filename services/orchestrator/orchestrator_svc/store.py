"""Postgres implementation of RunStore (runs, run_events, ideas, verdicts, dimension_scores, traces_index)."""

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from contracts import IdeaSource, RunKind, RunStatus, Verdict
from ideadb.models import DimensionScoreRow, Idea, IdeaVersion, RunEventRow, RunRow, TraceIndex, VerdictRow
from orchestrator_svc.machine import RunState


class RunNotFoundError(LookupError):
    pass


class PgRunStore:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def load(self, run_id: str) -> RunState:
        async with self.factory() as s:
            row = await s.get(RunRow, run_id)
            if row is None:
                raise RunNotFoundError(run_id)
            return RunState(
                run_id=row.id,
                status=RunStatus(row.status),
                state=dict(row.state or {}),
                kind=RunKind(row.kind),
                steps_done=list(row.steps_done or []),
                current_step=row.current_step,
                cost_usd=row.cost_usd,
                error=row.error,
                idea_version_id=row.idea_version_id,
                user_id=row.user_id,
            )

    async def save_progress(self, run: RunState) -> None:
        async with self.factory() as s:
            row = await s.get(RunRow, run.run_id)
            if row is None:
                raise RunNotFoundError(run.run_id)
            row.status = run.status.value
            row.state = dict(run.state)
            row.steps_done = list(run.steps_done)
            row.current_step = run.current_step
            row.cost_usd = run.cost_usd
            row.error = run.error
            await s.execute(
                insert(TraceIndex)
                .values(run_id=run.run_id, cost_usd=run.cost_usd, steps=len(run.steps_done), status=run.status.value)
                .on_conflict_do_update(
                    index_elements=[TraceIndex.run_id],
                    set_={
                        "cost_usd": run.cost_usd,
                        "steps": len(run.steps_done),
                        "status": run.status.value,
                        "updated_at": func.now(),
                    },
                )
            )
            await s.commit()

    async def add_event(
        self,
        run_id: str,
        type: str,
        step: str | None,
        data: dict[str, Any],
        cost_usd: float = 0.0,
        agent: str | None = None,
    ) -> None:
        async with self.factory() as s:
            seq = (
                await s.execute(select(func.coalesce(func.max(RunEventRow.seq), 0)).where(RunEventRow.run_id == run_id))
            ).scalar_one()
            s.add(
                RunEventRow(
                    run_id=run_id,
                    seq=seq + 1,
                    type=type,
                    step=step,
                    agent=agent or "orchestrator",
                    data=data,
                    cost_usd=cost_usd,
                )
            )
            await s.commit()

    async def save_verdict(self, run: RunState, verdict: Verdict) -> None:
        if run.idea_version_id is None:
            raise ValueError("run has no idea version")
        async with self.factory() as s:
            existing = (await s.execute(select(VerdictRow).where(VerdictRow.run_id == run.run_id))).scalar_one_or_none()
            if existing is not None:
                # a resumed run reaching save twice, or a student challenge: update in place
                existing.verdict = verdict.verdict.value
                existing.stability = verdict.stability.value
                existing.score = verdict.score
                existing.confidence = verdict.confidence
                existing.payload = verdict.model_dump(mode="json")
                await s.execute(delete(DimensionScoreRow).where(DimensionScoreRow.verdict_id == existing.id))
                row = existing
            else:
                row = VerdictRow(
                    run_id=run.run_id,
                    idea_version_id=run.idea_version_id,
                    verdict=verdict.verdict.value,
                    stability=verdict.stability.value,
                    score=verdict.score,
                    confidence=verdict.confidence,
                    engine_version=verdict.versions.engine,
                    payload=verdict.model_dump(mode="json"),
                )
                s.add(row)
            await s.flush()
            for d in verdict.scores:
                s.add(
                    DimensionScoreRow(
                        verdict_id=row.id,
                        dimension=d.dimension.value,
                        score=d.score,
                        confidence=d.confidence,
                        evidence_ids=d.evidence_ids,
                        rubric_version=d.rubric_version,
                        model=d.model,
                        reason=d.reason,
                    )
                )
            await s.commit()

    async def create_child(self, parent: RunState, title: str, text: str) -> str:
        """A Discover survivor becomes a generated idea with its own Validate run."""
        profile = parent.state["intake"]["profile"]
        async with self.factory() as s:
            idea = Idea(user_id=parent.user_id, title=title[:200], source=IdeaSource.GENERATED.value)
            s.add(idea)
            await s.flush()
            ver = IdeaVersion(
                idea_id=idea.id,
                version=1,
                title=title[:200],
                text=text[:5000],
                profile_version=profile.get("version", 1),
            )
            s.add(ver)
            await s.flush()
            run = RunRow(
                kind=RunKind.VALIDATE.value,
                user_id=parent.user_id,
                idea_id=idea.id,
                idea_version_id=ver.id,
                status=RunStatus.QUEUED.value,
                state={
                    "input": {
                        "idea": {"idea_id": idea.id, "version": 1, "title": title[:200], "text": text[:5000]},
                        "profile": profile,
                    },
                    "child_of": parent.run_id,
                },
            )
            s.add(run)
            await s.commit()
            return run.id

    async def unfinished(self) -> list[str]:
        async with self.factory() as s:
            rows = await s.execute(
                select(RunRow.id).where(RunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]))
            )
            return [r[0] for r in rows]
