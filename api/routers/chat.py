"""POST /chat -> Server-Sent Events stream of the assistant reply."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from api import data
from api.core.gemini import stream_chat
from api.core.rate_limit import (
    DAILY_LLM_CAP_REASON,
    enforce_llm_rate_limit,
    reserve_daily_llm_call,
)
from api.ml.retrieval import (
    detect_named_team,
    retrieval_public_sources,
    retrieve_context,
)
from api.schemas import ChatRequest

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("")
def chat(req: ChatRequest, request: Request):
    enforce_llm_rate_limit(request)
    team = data.get_team(req.team_id) if req.team_id else None
    if req.team_id and not team:
        raise HTTPException(404, f"Team '{req.team_id}' not found")

    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    # Feature 5 — DB retrieval layer: ground the answer in real data.
    last_user = next(
        (m["content"] for m in reversed(messages) if m["role"] == "user"),
        "",
    )
    if team is None:
        team = detect_named_team(last_user)
    retrieval = retrieve_context(last_user, team, messages=messages)
    context = {"team": team, "retrieval": retrieval}
    blocked_reason = None if reserve_daily_llm_call() else DAILY_LLM_CAP_REASON

    async def event_source():
        source_payload = json.dumps(
            {
                "rag_version": retrieval.get("version"),
                "sources": retrieval_public_sources(retrieval),
            },
            ensure_ascii=False,
        )
        yield f"data: {source_payload}\n\n"
        async for event in stream_chat(messages, context, blocked_reason=blocked_reason):
            payload = json.dumps(event, ensure_ascii=False)
            yield f"data: {payload}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
