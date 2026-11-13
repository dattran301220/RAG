from app.services.vector_store import ScoredChunkResult, VectorStoreService
from app.core.config import settings


def test_scored_chunk_result_dataclass():
    """Kiểm tra cấu trúc dataclass ScoredChunkResult lưu kết quả tìm kiếm ngữ nghĩa."""
    result = ScoredChunkResult(
        chunk_id="chunk-1",
        document_id="doc-123",
        course_id="CS101",
        page_number=5,
        chunk_text="Thuat toan tim kiem",
        score=0.88,
        metadata={"file_name": "giao_trinh.pdf"},
    )
    assert result.chunk_id == "chunk-1"
    assert result.document_id == "doc-123"
    assert result.course_id == "CS101"
    assert result.page_number == 5
    assert result.chunk_text == "Thuat toan tim kiem"
    assert result.score == 0.88
    assert result.metadata["file_name"] == "giao_trinh.pdf"


def test_vector_store_service_init():
    """Kiểm tra khởi tạo VectorStoreService nhận đúng cấu hình settings."""
    service = VectorStoreService()
    assert service.collection_name == settings.QDRANT_COLLECTION_NAME
    assert service.vector_size == 768
    assert service.client is not None
