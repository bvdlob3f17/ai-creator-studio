"""API endpoints for the draggable workbench concierge support agent."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.services.support.assistant import (
    answer_query,
    get_support_config,
    list_catalog,
    record_feedback,
)

router = APIRouter(prefix="/api/support", tags=["support"])


@router.get("/config")
def support_config(route: str = "/"):
    return get_support_config(current_route=route)


@router.get("/catalog")
def support_catalog(q: str = ""):
    return {"items": list_catalog(q=q)}


class SupportChatReq(BaseModel):
    message: str
    history: list[dict] = Field(default_factory=list)
    current_route: str = "/"
    use_llm: bool = True


@router.post("/chat")
def support_chat(req: SupportChatReq):
    return answer_query(
        message=req.message,
        history=req.history,
        current_route=req.current_route,
        use_llm=req.use_llm,
    )


class SupportFeedbackReq(BaseModel):
    query: str
    kind: str = "wishlist"
    note: str = ""
    route: str = "/"


@router.post("/feedback")
def support_feedback(req: SupportFeedbackReq, request: Request):
    user = getattr(request.state, "user", None) or {}
    return record_feedback(
        query=req.query,
        kind=req.kind,
        note=req.note,
        route=req.route,
        username=user.get("username", ""),
    )
