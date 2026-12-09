import json
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services.rag_engine import rag_engine

router = APIRouter()


class ChatRequest(BaseModel):
    """Dữ liệu đầu vào cho câu hỏi học thuật."""

    question: str = Field(..., description="Câu hỏi của sinh viên hoặc giảng viên")
    course_id: Optional[str] = Field(None, description="Mã môn học cần lọc (tùy chọn)")
    top_k: int = Field(5, ge=1, le=20, description="Số đoạn trích dẫn tối đa")
    score_threshold: float = Field(0.45, ge=0.0, le=1.0, description="Ngưỡng tương đồng tối thiểu")


class ChatResponse(BaseModel):
    """Phản hồi hỏi đáp đồng bộ kèm trích dẫn nguồn."""

    question: str
    answer: str
    citations: List[Dict[str, Any]]


def _validate_question(question: str) -> str:
    """Đảm bảo câu hỏi không rỗng sau khi loại bỏ khoảng trắng."""
    clean = question.strip() if question else ""
    if not clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Câu hỏi không được để trống.",
        )
    return clean


@router.post("", response_model=ChatResponse, summary="Hỏi đáp RAG đồng bộ")
def chat_sync(payload: ChatRequest) -> Dict[str, Any]:
    """Nhận câu hỏi học thuật và trả về câu trả lời hoàn chỉnh kèm trích dẫn."""
    clean_question = _validate_question(payload.question)
    return rag_engine.query(
        question=clean_question,
        course_id=payload.course_id,
        top_k=payload.top_k,
        score_threshold=payload.score_threshold,
    )


@router.post("/stream", summary="Hỏi đáp RAG Streaming (SSE)")
def chat_stream(payload: ChatRequest) -> StreamingResponse:
    """
    Hỏi đáp học thuật theo thời gian thực qua Server-Sent Events:
    1. Gửi sự kiện 'citations' chứa nguồn tham khảo.
    2. Gửi từng sự kiện 'token' khi LLM sinh chữ.
    3. Kết thúc bằng sự kiện 'done'.
    """
    clean_question = _validate_question(payload.question)
    citations, token_stream = rag_engine.query_stream(
        question=clean_question,
        course_id=payload.course_id,
        top_k=payload.top_k,
        score_threshold=payload.score_threshold,
    )

    async def event_generator() -> AsyncIterator[str]:
        try:
            citations_event = json.dumps(
                {"type": "citations", "citations": citations},
                ensure_ascii=False,
            )
            yield f"data: {citations_event}\n\n"

            for token in token_stream:
                token_event = json.dumps(
                    {"type": "token", "token": token},
                    ensure_ascii=False,
                )
                yield f"data: {token_event}\n\n"

            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception as exc:
            error_event = json.dumps(
                {"type": "error", "detail": str(exc)},
                ensure_ascii=False,
            )
            yield f"data: {error_event}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
