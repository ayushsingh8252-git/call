"""Pickup has no sign-in. Everything a person does in the app is done as the owner account."""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import User, Workspace, WorkspaceMember
from app.schemas.settings import WorkspaceSettings
from app.services.demo import DEMO_SETTINGS


async def create_account(db: AsyncSession, email: str, full_name: str, workspace_name: str) -> User:
    """A person, their workspace, and a separate demo workspace that never dials."""
    user = User(email=email.lower(), full_name=full_name, password_hash="")
    own = Workspace(name=workspace_name, settings=WorkspaceSettings(business_name=workspace_name).model_dump(mode="json"))
    demo = Workspace(name="UrbanNest Properties", is_demo=True, settings=DEMO_SETTINGS.model_dump(mode="json"))
    db.add_all([user, own, demo])
    await db.flush()
    db.add_all([WorkspaceMember(workspace_id=w.id, user_id=user.id, role="owner") for w in (own, demo)])
    await db.flush()
    return user


async def get_owner(db: AsyncSession) -> User:
    """The first owner. Created on the first visit, once, however many requests arrive together."""
    stmt = (select(User).join(WorkspaceMember, WorkspaceMember.user_id == User.id).where(WorkspaceMember.role == "owner")
            .order_by(User.created_at).limit(1))
    if owner := await db.scalar(stmt):
        return owner
    await db.execute(text("select pg_advisory_xact_lock(hashtextextended('pickup-owner', 0))"))
    owner = await db.scalar(stmt) or await create_account(db, "owner@pickup.local", "Owner", "My business")
    await db.commit()
    return owner
