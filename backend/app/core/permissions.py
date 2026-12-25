"""Which workspace a request is for, and what it may do there. There is no sign-in: see services/accounts.py."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.models import AuditLog, User, Workspace, WorkspaceMember
from app.database.session import get_db
from app.services.accounts import get_owner

RANK = {"viewer": 0, "agent": 1, "admin": 2, "owner": 3}
Db = Annotated[AsyncSession, Depends(get_db)]


def check_csrf(request: Request) -> None:
    """Stops other websites from writing through a visitor's browser: they cannot send this header without CORS approval."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    if request.headers.get("x-requested-with") != "pickup" or (origin and origin != get_settings().frontend_url):
        raise HTTPException(403, "Request blocked: it did not come from the app.")


async def current_user(request: Request, db: Db) -> User:
    check_csrf(request)
    return await get_owner(db)


CurrentUser = Annotated[User, Depends(current_user)]


@dataclass(slots=True)
class Ctx:
    db: AsyncSession
    user: User
    workspace: Workspace
    role: str

    @property
    def ws_id(self) -> uuid.UUID:
        return self.workspace.id

    async def get[T](self, model: type[T], id: uuid.UUID, *, lock: bool = False) -> T:
        """Fetches a row of this workspace. Another workspace's row is indistinguishable from a missing one."""
        stmt = select(model).where(model.id == id, model.workspace_id == self.ws_id)  # type: ignore[attr-defined]
        if hasattr(model, "deleted_at"):
            stmt = stmt.where(model.deleted_at.is_(None))
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise HTTPException(404, "Not found.")
        return row

    async def member(self, user_id: uuid.UUID | None) -> uuid.UUID | None:
        if user_id and not await self.db.scalar(select(WorkspaceMember.id).where(
                WorkspaceMember.workspace_id == self.ws_id, WorkspaceMember.user_id == user_id)):
            raise HTTPException(422, "That person is not in this workspace.")
        return user_id

    def audit(self, action: str, target: object = "", **detail: Any) -> None:
        self.db.add(AuditLog(workspace_id=self.ws_id, user_id=self.user.id, action=action, target=str(target)[:200],
                             detail=detail))


def require(minimum: str):
    async def dependency(user: CurrentUser, db: Db, x_workspace_id: Annotated[uuid.UUID, Header()]) -> Ctx:
        row = (await db.execute(select(Workspace, WorkspaceMember.role).join(
            WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id).where(
            Workspace.id == x_workspace_id, WorkspaceMember.user_id == user.id))).first()
        if not row:
            raise HTTPException(404, "Workspace not found.")
        if RANK[row[1]] < RANK[minimum]:
            raise HTTPException(403, "Your role does not allow this.")
        return Ctx(db, user, row[0], row[1])
    return dependency


Viewer = Annotated[Ctx, Depends(require("viewer"))]
Agent = Annotated[Ctx, Depends(require("agent"))]
Admin = Annotated[Ctx, Depends(require("admin"))]
