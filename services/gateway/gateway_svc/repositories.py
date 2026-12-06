"""Repository layer: the only code in the gateway that talks SQL. One class per aggregate."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ideadb.models import Idea, IdeaVersion, ProfileRow, RunEventRow, RunRow, User, VerdictRow


class UserRepo:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s

    async def by_email(self, email: str) -> User | None:
        return (await self.s.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()

    async def add(self, email: str, password_hash: str) -> User:
        u = User(email=email.lower(), password_hash=password_hash)
        self.s.add(u)
        await self.s.flush()
        return u


class ProfileRepo:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s

    async def get(self, user_id: str) -> ProfileRow | None:
        return await self.s.get(ProfileRow, user_id)

    async def upsert(self, user_id: str, values: dict[str, Any]) -> ProfileRow:
        row = await self.get(user_id)
        if row is None:
            row = ProfileRow(user_id=user_id, version=1, **values)
            self.s.add(row)
        else:
            for k, v in values.items():
                setattr(row, k, v)
            row.version += 1
            row.updated_at = func.now()  # type: ignore[assignment]
        await self.s.flush()
        await self.s.refresh(row)
        return row


class IdeaRepo:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s

    async def add(self, user_id: str, title: str, source: str = "own") -> Idea:
        idea = Idea(user_id=user_id, title=title, source=source)
        self.s.add(idea)
        await self.s.flush()
        return idea

    async def add_version(self, idea_id: str, version: int, title: str, text: str, profile_version: int) -> IdeaVersion:
        v = IdeaVersion(idea_id=idea_id, version=version, title=title, text=text, profile_version=profile_version)
        self.s.add(v)
        await self.s.flush()
        return v

    async def list_for_user(self, user_id: str) -> list[tuple[Idea, int]]:
        latest = func.max(IdeaVersion.version)
        rows = await self.s.execute(
            select(Idea, latest)
            .join(IdeaVersion, IdeaVersion.idea_id == Idea.id)
            .where(Idea.user_id == user_id)
            .group_by(Idea.id)
            .order_by(Idea.created_at.desc())
        )
        return [(r[0], int(r[1])) for r in rows]


class RunRepo:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s

    async def add(self, run: RunRow) -> RunRow:
        self.s.add(run)
        await self.s.flush()
        return run

    async def get_for_user(self, run_id: str, user_id: str) -> RunRow | None:
        return (
            await self.s.execute(select(RunRow).where(RunRow.id == run_id, RunRow.user_id == user_id))
        ).scalar_one_or_none()

    async def verdict(self, run_id: str) -> VerdictRow | None:
        return (await self.s.execute(select(VerdictRow).where(VerdictRow.run_id == run_id))).scalar_one_or_none()

    async def version_number(self, idea_version_id: str | None) -> int | None:
        if idea_version_id is None:
            return None
        v = await self.s.get(IdeaVersion, idea_version_id)
        return v.version if v else None

    async def events(self, run_id: str, after: int = 0) -> list[RunEventRow]:
        rows = await self.s.execute(
            select(RunEventRow).where(RunEventRow.run_id == run_id, RunEventRow.seq > after).order_by(RunEventRow.seq)
        )
        return list(rows.scalars())


class VersionRepo:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s

    async def idea_for_user(self, idea_id: str, user_id: str) -> Idea | None:
        return (
            await self.s.execute(select(Idea).where(Idea.id == idea_id, Idea.user_id == user_id))
        ).scalar_one_or_none()

    async def versions(self, idea_id: str) -> list[IdeaVersion]:
        rows = await self.s.execute(
            select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version)
        )
        return list(rows.scalars())

    async def latest_run(self, version_id: str) -> RunRow | None:
        """The most recent validate run of a version (a version can be re-run)."""
        rows = await self.s.execute(
            select(RunRow).where(RunRow.idea_version_id == version_id).order_by(RunRow.created_at.desc()).limit(1)
        )
        return rows.scalar_one_or_none()
