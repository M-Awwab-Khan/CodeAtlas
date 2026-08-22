import uuid

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession
from app.core.db import session_factory
from app.core.security import decode_access_token
from app.models import Repository
from app.schemas.chat import ChatMessageRead, ChatSessionRead, SessionCreate
from app.services.chat import create_session, get_owned_session, stream_answer

router = APIRouter(tags=["chat"])


@router.post("/repositories/{repo_id}/sessions", status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    repo_id: uuid.UUID,
    payload: SessionCreate | None,
    current_user: CurrentUser,
    db: DBSession,
) -> ChatSessionRead:
    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    chat_session = await create_session(
        db, repo_id, current_user.id, payload.title if payload else None
    )
    return ChatSessionRead.model_validate(chat_session)


@router.get("/sessions/{session_id}/messages")
async def list_messages(
    session_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
) -> list[ChatMessageRead]:
    from app.models import ChatMessage

    chat_session = await get_owned_session(db, session_id, current_user.id)
    if chat_session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    rows = await db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == chat_session.id)
        .order_by(ChatMessage.created_at.asc())
    )
    return [ChatMessageRead.model_validate(m) for m in rows]


@router.websocket("/sessions/{session_id}/stream")
async def stream_session(
    websocket: WebSocket,
    session_id: uuid.UUID,
    token: str = Query(),
):
    await websocket.accept()
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except Exception:
        await websocket.close(code=4401)
        return

    async with session_factory() as db:
        from fastapi import Depends  # noqa: F401

        from app.models import ChatSession

        chat_session = await db.scalar(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        if chat_session is None:
            await websocket.close(code=4404)
            return

        while True:
            try:
                incoming = await websocket.receive_json()
            except WebSocketDisconnect:
                return
            if incoming.get("type") != "message":
                await websocket.send_json(
                    {"type": "error", "code": "bad_frame", "message": "expected type=message"}
                )
                continue

            question = str(incoming.get("content", "")).strip()
            if not question:
                await websocket.send_json(
                    {"type": "error", "code": "empty_message", "message": "content is required"}
                )
                continue

            async def send(frame: dict) -> None:
                await websocket.send_json(frame)

            await stream_answer(db, chat_session, question, send)
