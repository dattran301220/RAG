import json
import pytest
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.responses import StreamingResponse


def test_chat_sync_success():
    """Kiểm tra endpoint hỏi đáp đồng bộ trả về câu trả lời và trích dẫn."""
    from app.api.v1.chat import chat_sync, ChatRequest

    mock_response = {
        "question": "Cây nhị phân tìm kiếm là gì?",
        "answer": "Là cấu trúc dữ liệu dạng cây... [Giáo trình CTDL, Trang 42]",
        "citations": [
            {
                "chunk_id": "c1",
                "document_id": "doc-1",
                "course_id": "CS101",
                "page_number": 42,
                "file_name": "Giáo trình CTDL",
                "score": 0.91,
                "chunk_text": "Cây nhị phân tìm kiếm...",
            }
        ],
    }

    with patch("app.api.v1.chat.rag_engine") as mock_rag:
        mock_rag.query.return_value = mock_response
        req = ChatRequest(question="Cây nhị phân tìm kiếm là gì?", course_id="CS101")
        result = chat_sync(payload=req)

        mock_rag.query.assert_called_once_with(
            question="Cây nhị phân tìm kiếm là gì?",
            course_id="CS101",
            top_k=5,
            score_threshold=0.45,
        )
        assert result["answer"] == mock_response["answer"]
        assert len(result["citations"]) == 1


def test_chat_sync_empty_question_raises_400():
    """Kiểm tra từ chối câu hỏi rỗng với mã lỗi 400."""
    from app.api.v1.chat import chat_sync, ChatRequest

    req = ChatRequest(question="   ")
    with pytest.raises(HTTPException) as exc_info:
        chat_sync(payload=req)

    assert exc_info.value.status_code == 400


def _drain_async_gen(agen):
    """Thu thập toàn bộ phần tử từ async generator đồng bộ không phụ thuộc event loop ngoài."""
    items = []
    while True:
        try:
            agen.__anext__().send(None)
        except StopIteration as stop:
            items.append(stop.value)
        except StopAsyncIteration:
            break
    return items


def test_chat_stream_sse_events():
    """Kiểm tra endpoint streaming trả về SSE đúng thứ tự: citations -> tokens -> done."""
    from app.api.v1.chat import chat_stream, ChatRequest

    mock_citations = [
        {
            "chunk_id": "c1",
            "document_id": "doc-1",
            "course_id": "CS101",
            "page_number": 10,
            "file_name": "Slide Chương 2",
            "score": 0.88,
            "chunk_text": "Đệ quy là...",
        }
    ]

    with patch("app.api.v1.chat.rag_engine") as mock_rag:
        mock_rag.query_stream.return_value = (mock_citations, iter(["Đệ quy ", "là ", "kỹ thuật..."]))
        req = ChatRequest(question="Đệ quy là gì?", course_id="CS101")
        response = chat_stream(payload=req)

        assert isinstance(response, StreamingResponse)
        assert response.media_type == "text/event-stream"

        events = []
        for chunk in _drain_async_gen(response.body_iterator):
            text = chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk
            if text.startswith("data: "):
                events.append(json.loads(text[len("data: "):].strip()))

        assert events[0]["type"] == "citations"
        assert events[0]["citations"] == mock_citations
        assert [e["token"] for e in events[1:4]] == ["Đệ quy ", "là ", "kỹ thuật..."]
        assert events[-1]["type"] == "done"
