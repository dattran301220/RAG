import io
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.db.models import Course, Document, IngestStatus
from app.db.session import get_db
from app.services.storage import storage_service
from app.services.vector_store import vector_store_service
from app.workers.ingestion import process_document_task

router = APIRouter()

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "md"}


def _serialize_document(doc: Document) -> Dict[str, Any]:
    """Chuyển đổi bản ghi ORM Document thành dictionary trả về cho API."""
    return {
        "id": doc.id,
        "course_id": doc.course_id,
        "file_name": doc.file_name,
        "file_type": doc.file_type,
        "file_size": doc.file_size,
        "minio_path": doc.minio_path,
        "status": doc.status,
        "error_message": doc.error_message,
        "chunks_count": doc.chunks_count,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED, summary="Tải lên tài liệu học thuật")
def upload_document(
    file: UploadFile = File(...),
    course_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Nhận tệp tài liệu (PDF, DOCX, TXT, MD), lưu vào MinIO,
    tạo bản ghi PostgreSQL (PENDING) và đẩy job xử lý nền sang Celery.
    """
    filename = file.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Định dạng không hỗ trợ. Chỉ chấp nhận: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    content = file.file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File rỗng không thể xử lý.",
        )

    normalized_course_id = course_id.strip() if course_id and course_id.strip() else None
    if normalized_course_id:
        course = db.query(Course).filter(Course.id == normalized_course_id).first()
        if not course:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy môn học với id '{normalized_course_id}'.",
            )

    doc_id = str(uuid.uuid4())
    folder = normalized_course_id or "general"
    minio_path = f"{folder}/{doc_id}_{filename}"

    storage_service.upload_file(
        file_data=io.BytesIO(content),
        object_name=minio_path,
        length=len(content),
        content_type=file.content_type or "application/octet-stream",
    )

    doc = Document(
        id=doc_id,
        course_id=normalized_course_id,
        file_name=filename,
        file_type=ext,
        file_size=len(content),
        minio_path=minio_path,
        status=IngestStatus.PENDING,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    process_document_task.delay(doc_id)

    response = _serialize_document(doc)
    response["message"] = "Đã tải lên tài liệu và đưa vào hàng đợi xử lý nền."
    return response


@router.get("", summary="Danh sách tài liệu học thuật")
def list_documents(
    course_id: Optional[str] = None,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Lấy danh sách tài liệu, hỗ trợ lọc theo course_id, mới nhất lên đầu."""
    query = db.query(Document)
    if course_id:
        query = query.filter(Document.course_id == course_id)
    documents = query.order_by(Document.created_at.desc()).all()
    return [_serialize_document(doc) for doc in documents]


@router.post("/{doc_id}/reindex", summary="Xử lý lại (Re-index) tài liệu")
def reindex_document(
    doc_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Đặt lại trạng thái tài liệu về PENDING và đẩy lại tác vụ nạp nền."""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy tài liệu '{doc_id}'.",
        )

    doc.status = IngestStatus.PENDING
    doc.error_message = None
    db.commit()
    db.refresh(doc)

    process_document_task.delay(doc_id)

    response = _serialize_document(doc)
    response["message"] = "Đã đưa tài liệu vào hàng đợi xử lý lại."
    return response


@router.delete("/{doc_id}", summary="Xóa tài liệu đồng bộ 3 tầng")
def delete_document(
    doc_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    """Xóa đồng bộ vector (Qdrant), tệp gốc (MinIO) và metadata (PostgreSQL)."""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy tài liệu '{doc_id}'.",
        )

    vector_store_service.delete_chunks_by_document(doc_id)
    storage_service.delete_file(doc.minio_path)
    db.delete(doc)
    db.commit()

    return {
        "status": "deleted",
        "document_id": doc_id,
    }
