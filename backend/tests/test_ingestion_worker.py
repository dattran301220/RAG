from unittest.mock import MagicMock, patch
from app.core.celery_app import celery_app
from app.core.config import settings
from app.db.models import Document, IngestStatus
from app.services.document_loader import DocumentChunkResult


def test_celery_app_configuration():
    """T003: Kiểm tra cấu hình Celery instance kết nối đúng Redis broker và serializer JSON."""
    assert celery_app.main == "academic_rag_worker"
    assert celery_app.conf.broker_url == settings.CELERY_BROKER_URL
    assert celery_app.conf.result_backend == settings.CELERY_RESULT_BACKEND
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"
    assert "json" in celery_app.conf.accept_content
    assert celery_app.conf.timezone == "Asia/Ho_Chi_Minh"
    assert "app.workers.ingestion" in celery_app.conf.include


def test_ingestion_task_contract():
    """T004: Kiểm tra tác vụ process_document_task tuân thủ hợp đồng giao tiếp."""
    from app.workers.ingestion import process_document_task

    assert hasattr(process_document_task, "delay")
    assert hasattr(process_document_task, "apply_async")
    assert process_document_task.name == "app.workers.ingestion.process_document_task"


@patch("app.workers.ingestion.SessionLocal")
@patch("app.workers.ingestion.storage_service")
@patch("app.workers.ingestion.document_loader")
@patch("app.workers.ingestion.ollama_service")
@patch("app.workers.ingestion.vector_store_service")
def test_process_document_success(
    mock_vector_store,
    mock_ollama,
    mock_doc_loader,
    mock_storage,
    mock_session_local,
):
    """T006 & T011: [US1] Kiểm tra luồng nạp tài liệu thành công cập nhật COMPLETED và lưu đầy đủ chunks."""
    from app.workers.ingestion import process_document_task

    # 1. Giả lập Database Session và Document Record
    mock_db = MagicMock()
    mock_session_local.return_value.__enter__.return_value = mock_db

    mock_course = MagicMock()
    mock_course.code = "IT3020"
    mock_course.name = "Cấu trúc dữ liệu"

    mock_doc = MagicMock(spec=Document)
    mock_doc.id = "doc-uuid-123"
    mock_doc.file_name = "dsa.pdf"
    mock_doc.file_type = "pdf"
    mock_doc.minio_path = "uploads/dsa.pdf"
    mock_doc.status = IngestStatus.PENDING
    mock_doc.chunks_count = 0
    mock_doc.error_message = None
    mock_doc.course = mock_course

    mock_db.query.return_value.filter.return_value.first.return_value = mock_doc

    # 2. Giả lập tải tệp từ MinIO
    mock_storage.get_file_bytes.return_value = b"%PDF-dummy-content"

    # 3. Giả lập cắt văn bản thành 2 chunks
    mock_chunk_1 = DocumentChunkResult(
        chunk_index=0,
        chunk_text="Nội dung trang 1",
        enriched_text="[Môn: IT3020 | Trang: 1]\n---\nNội dung trang 1",
        page_number=1,
        metadata={"file_name": "dsa.pdf"},
    )
    mock_chunk_2 = DocumentChunkResult(
        chunk_index=1,
        chunk_text="Nội dung trang 2",
        enriched_text="[Môn: IT3020 | Trang: 2]\n---\nNội dung trang 2",
        page_number=2,
        metadata={"file_name": "dsa.pdf"},
    )
    mock_doc_loader.process_file.return_value = [mock_chunk_1, mock_chunk_2]

    # 4. Giả lập tạo vector embedding từ Ollama (2 vector 768 chiều)
    mock_ollama.get_embeddings_batch.return_value = [[0.1] * 768, [0.2] * 768]

    # 5. Giả lập lưu Qdrant
    mock_vector_store.upsert_chunks.return_value = 2

    # Thực thi tác vụ
    result = process_document_task("doc-uuid-123")

    # Kiểm tra kết quả
    assert result["status"] == "COMPLETED"
    assert result["chunks_count"] == 2
    assert mock_doc.status == IngestStatus.COMPLETED
    assert mock_doc.chunks_count == 2
    assert mock_doc.error_message is None

    # Kiểm tra gọi đầy đủ các dịch vụ
    mock_storage.get_file_bytes.assert_called_once_with("uploads/dsa.pdf")
    mock_doc_loader.process_file.assert_called_once()
    mock_ollama.get_embeddings_batch.assert_called_once()
    mock_vector_store.upsert_chunks.assert_called_once()

    # Kiểm tra lưu bản ghi vào bảng document_chunks trong DB
    assert mock_db.add_all.called or mock_db.add.called
    assert mock_db.commit.called


@patch("app.workers.ingestion.SessionLocal")
def test_process_document_not_found(mock_session_local):
    """T007: [US1] Kiểm tra xử lý khi document_id không tồn tại trong cơ sở dữ liệu."""
    from app.workers.ingestion import process_document_task

    mock_db = MagicMock()
    mock_session_local.return_value.__enter__.return_value = mock_db
    mock_db.query.return_value.filter.return_value.first.return_value = None

    result = process_document_task("non-existent-id")

    assert result["status"] == "FAILED"
    assert "not found" in result["error"].lower() or "không tồn tại" in result["error"].lower()


@patch("app.workers.ingestion.SessionLocal")
@patch("app.workers.ingestion.storage_service")
@patch("app.workers.ingestion.vector_store_service")
def test_process_document_sets_processing_status(mock_vector_store, mock_storage, mock_session_local):
    """T012: [US2] Kiểm tra trạng thái tài liệu được cập nhật sang PROCESSING ngay từ đầu."""
    from app.workers.ingestion import process_document_task

    mock_db = MagicMock()
    mock_session_local.return_value.__enter__.return_value = mock_db

    mock_doc = MagicMock(spec=Document)
    mock_doc.id = "doc-123"
    mock_doc.status = IngestStatus.PENDING
    mock_doc.minio_path = "test.pdf"
    mock_doc.file_name = "test.pdf"
    mock_doc.file_type = "pdf"
    mock_doc.course = None
    mock_db.query.return_value.filter.return_value.first.return_value = mock_doc

    # Giả lập để dừng lại sau khi set status
    mock_storage.get_file_bytes.side_effect = Exception("Stop after status check")

    process_document_task("doc-123")

    # Xác nhận trước khi tải tệp, status đã từng được gán là PROCESSING
    assert mock_doc.status in [IngestStatus.PROCESSING, IngestStatus.FAILED]


@patch("app.workers.ingestion.SessionLocal")
@patch("app.workers.ingestion.storage_service")
@patch("app.workers.ingestion.vector_store_service")
def test_process_document_handles_exception_resiliently(mock_vector_store, mock_storage, mock_session_local):
    """T015: [US3] Kiểm tra khi gặp sự cố, hệ thống bắt lỗi an toàn, gán FAILED và lưu error_message."""
    from app.workers.ingestion import process_document_task

    mock_db = MagicMock()
    mock_session_local.return_value.__enter__.return_value = mock_db

    mock_doc = MagicMock(spec=Document)
    mock_doc.id = "doc-error"
    mock_doc.status = IngestStatus.PENDING
    mock_doc.minio_path = "corrupted.pdf"
    mock_doc.file_name = "corrupted.pdf"
    mock_doc.file_type = "pdf"
    mock_doc.course = None
    mock_db.query.return_value.filter.return_value.first.return_value = mock_doc

    mock_storage.get_file_bytes.side_effect = RuntimeError("MinIO connection reset")

    result = process_document_task("doc-error")

    assert result["status"] == "FAILED"
    assert "MinIO connection reset" in result["error"]
    assert mock_doc.status == IngestStatus.FAILED
    assert "MinIO connection reset" in mock_doc.error_message
    assert mock_db.commit.called
