import io
import pytest
from unittest.mock import MagicMock, patch
from fastapi import HTTPException, UploadFile
from app.db.models import Document, Course, IngestStatus


def test_upload_document_success():
    """Kiểm tra upload tài liệu hợp lệ: lưu MinIO, ghi PostgreSQL và đẩy job Celery."""
    from app.api.v1.documents import upload_document

    mock_db = MagicMock()
    mock_course = Course(id="course-1", code="CS101", name="Nhập môn Lập trình")
    mock_db.query.return_value.filter.return_value.first.return_value = mock_course

    fake_file = UploadFile(
        filename="giao_trinh.pdf",
        file=io.BytesIO(b"%PDF-1.4 sample academic content"),
    )

    with (
        patch("app.api.v1.documents.storage_service") as mock_storage,
        patch("app.api.v1.documents.process_document_task") as mock_task,
    ):
        mock_storage.upload_file.return_value = "course-1/doc_giao_trinh.pdf"

        result = upload_document(
            file=fake_file,
            course_id="course-1",
            db=mock_db,
        )

        mock_storage.upload_file.assert_called_once()
        mock_db.add.assert_called_once()
        mock_db.commit.assert_called_once()
        mock_task.delay.assert_called_once()
        assert result["file_name"] == "giao_trinh.pdf"
        assert result["file_type"] == "pdf"
        assert result["status"] == IngestStatus.PENDING


def test_upload_document_invalid_extension():
    """Kiểm tra từ chối file có định dạng không được hỗ trợ."""
    from app.api.v1.documents import upload_document

    mock_db = MagicMock()
    fake_file = UploadFile(
        filename="virus.exe",
        file=io.BytesIO(b"MZ..."),
    )

    with pytest.raises(HTTPException) as exc_info:
        upload_document(file=fake_file, course_id=None, db=mock_db)

    assert exc_info.value.status_code == 400


def test_upload_document_empty_file():
    """Kiểm tra từ chối file rỗng (0 bytes)."""
    from app.api.v1.documents import upload_document

    mock_db = MagicMock()
    fake_file = UploadFile(
        filename="empty.pdf",
        file=io.BytesIO(b""),
    )

    with pytest.raises(HTTPException) as exc_info:
        upload_document(file=fake_file, course_id=None, db=mock_db)

    assert exc_info.value.status_code == 400


def test_list_documents_with_filter():
    """Kiểm tra lấy danh sách tài liệu có lọc theo course_id."""
    from app.api.v1.documents import list_documents

    mock_db = MagicMock()
    doc1 = Document(
        id="doc-1",
        course_id="course-1",
        file_name="bai_giang_1.pdf",
        file_type="pdf",
        file_size=1024,
        minio_path="course-1/doc-1.pdf",
        status=IngestStatus.COMPLETED,
        chunks_count=12,
    )
    query_chain = mock_db.query.return_value
    query_chain.filter.return_value.order_by.return_value.all.return_value = [doc1]

    results = list_documents(course_id="course-1", db=mock_db)

    assert len(results) == 1
    assert results[0]["id"] == "doc-1"
    assert results[0]["status"] == IngestStatus.COMPLETED
    assert results[0]["chunks_count"] == 12


def test_delete_document_syncs_three_layers():
    """Kiểm tra xóa tài liệu đồng bộ cả 3 tầng: Qdrant, MinIO và PostgreSQL."""
    from app.api.v1.documents import delete_document

    mock_db = MagicMock()
    doc = Document(
        id="doc-1",
        course_id="course-1",
        file_name="bai_giang_1.pdf",
        file_type="pdf",
        file_size=1024,
        minio_path="course-1/doc-1.pdf",
        status=IngestStatus.COMPLETED,
    )
    mock_db.query.return_value.filter.return_value.first.return_value = doc

    with (
        patch("app.api.v1.documents.vector_store_service") as mock_qdrant,
        patch("app.api.v1.documents.storage_service") as mock_minio,
    ):
        result = delete_document(doc_id="doc-1", db=mock_db)

        mock_qdrant.delete_chunks_by_document.assert_called_once_with("doc-1")
        mock_minio.delete_file.assert_called_once_with("course-1/doc-1.pdf")
        mock_db.delete.assert_called_once_with(doc)
        mock_db.commit.assert_called_once()
        assert result["status"] == "deleted"
        assert result["document_id"] == "doc-1"


def test_delete_document_not_found():
    """Kiểm tra trả về lỗi 404 khi xóa tài liệu không tồn tại."""
    from app.api.v1.documents import delete_document

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        delete_document(doc_id="missing-id", db=mock_db)

    assert exc_info.value.status_code == 404


def test_reindex_document_success():
    """Kiểm tra kích hoạt re-index tài liệu đẩy lại task sang Celery."""
    from app.api.v1.documents import reindex_document

    mock_db = MagicMock()
    doc = Document(
        id="doc-1",
        course_id="course-1",
        file_name="bai_giang_1.pdf",
        file_type="pdf",
        file_size=1024,
        minio_path="course-1/doc-1.pdf",
        status=IngestStatus.FAILED,
        error_message="Timeout earlier",
    )
    mock_db.query.return_value.filter.return_value.first.return_value = doc

    with patch("app.api.v1.documents.process_document_task") as mock_task:
        result = reindex_document(doc_id="doc-1", db=mock_db)

        assert doc.status == IngestStatus.PENDING
        assert doc.error_message is None
        mock_db.commit.assert_called_once()
        mock_task.delay.assert_called_once_with("doc-1")
        assert result["status"] == IngestStatus.PENDING
