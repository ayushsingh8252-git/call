"""The owner, their workspaces, and the people work can be assigned to. There is no sign-in."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.core.permissions import Admin, CurrentUser, Db, Viewer
from app.database.models import User, Workspace, WorkspaceMember
from app.schemas.settings import WorkspaceSettings

router = APIRouter(tags=["workspace"])


class NewMember(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)


class MePatch(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)


class WorkspacePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    settings: WorkspaceSettings | None = None


@router.get("/me")
async def me(user: CurrentUser, db: Db):
    rows = await db.execute(select(Workspace, WorkspaceMember.role).join(
        WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id).where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.is_demo, Workspace.created_at))
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "workspaces": [
        {"id": str(w.id), "name": w.name, "is_demo": w.is_demo, "role": role} for w, role in rows]}


@router.patch("/me")
async def patch_me(body: MePatch, user: CurrentUser, db: Db):
    user.full_name = body.full_name
    await db.commit()
    return {"ok": True}


@router.get("/workspace")
async def get_workspace(ctx: Viewer):
    members = await ctx.db.execute(select(User, WorkspaceMember.role).join(
        WorkspaceMember, WorkspaceMember.user_id == User.id).where(WorkspaceMember.workspace_id == ctx.ws_id)
        .order_by(User.full_name))
    return {"id": str(ctx.ws_id), "name": ctx.workspace.name, "is_demo": ctx.workspace.is_demo,
            "settings": WorkspaceSettings.model_validate(ctx.workspace.settings).model_dump(mode="json"),
            "members": [{"id": str(u.id), "name": u.full_name, "email": u.email, "role": r} for u, r in members]}


@router.patch("/workspace")
async def patch_workspace(body: WorkspacePatch, ctx: Admin):
    if body.name:
        ctx.workspace.name = body.name
    if body.settings:
        ctx.workspace.settings = body.settings.model_dump(mode="json")
    ctx.audit("workspace.updated")
    await ctx.db.commit()
    return {"ok": True}


@router.post("/workspace/members", status_code=201)
async def add_member(body: NewMember, ctx: Admin):
    """Someone leads and handovers can be assigned to."""
    if await ctx.db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "Someone with this email is already on a team.")
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash="")
    ctx.db.add(user)
    await ctx.db.flush()
    ctx.db.add(WorkspaceMember(workspace_id=ctx.ws_id, user_id=user.id, role="agent"))
    ctx.audit("member.added", user.id)
    await ctx.db.commit()
    return {"id": str(user.id)}
