import logging
import uuid
from typing import Dict, Any, List

from app.core.celery_app import celery_app
from app.db.session import SessionLocal
from app.db.models import Document, DocumentChunk, IngestStatus
from app.services.storage import storage_service
from app.services.document_loader import document_loader
from app.services.llm_provider import ollama_service
from app.services.vector_store import vector_store_service

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.ingestion.process_document_task", bind=True)
def process_document_task(self, document_id: str) -> Dict[str, Any]:
    """
    Tác vụ Celery nạp tài liệu học thuật ngầm dưới nền:
    1. Cập nhật trạng thái PROCESSING
    2. Dọn dẹp vector cũ nếu re-indexing
    3. Tải tệp từ MinIO
    4. Trích xuất trang và cắt chunk ngữ nghĩa (DocumentLoader)
    5. Vector hóa ngữ nghĩa theo lô (OllamaService)
    6. Lưu trữ vào Vector Store (VectorStoreService)
    7. Ghi bản ghi vào bảng document_chunks và cập nhật COMPLETED trong PostgreSQL
    """
    logger.info(f"[Celery Ingestion] Bắt đầu nhận xử lý tài liệu: {document_id}")

    with SessionLocal() as db:
        document = db.query(Document).filter(Document.id == document_id).first()
        if not document:
            error_msg = f"Tài liệu không tồn tại: {document_id}"
            logger.error(f"[Celery Ingestion] {error_msg}")
            return {
                "document_id": document_id,
                "status": "FAILED",
                "chunks_count": 0,
                "error": error_msg,
                "message": "Nạp tài liệu thất bại",
            }

        try:
            # 1. Cập nhật trạng thái PROCESSING và commit ngay để client theo dõi được
            document.status = IngestStatus.PROCESSING
            document.error_message = None
            db.commit()
            logger.info(f"[Celery Ingestion] Đã cập nhật trạng thái PROCESSING cho tài liệu {document_id}")

            # 2. Xóa các vector và chunks cũ nếu đây là tiến trình Re-index
            vector_store_service.delete_chunks_by_document(document_id)
            db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).delete()
            db.commit()

            # 3. Tải tệp từ MinIO về bộ nhớ
            logger.info(f"[Celery Ingestion] Đang tải tệp từ MinIO: {document.minio_path}")
            file_bytes = storage_service.get_file_bytes(document.minio_path)

            # 4. Trích xuất và cắt nhỏ văn bản kèm header ngữ cảnh
            course_code = document.course.code if document.course else ""
            course_name = document.course.name if document.course else ""

            logger.info(f"[Celery Ingestion] Bắt đầu phân đoạn tài liệu: {document.file_name}")
            chunk_results = document_loader.process_file(
                file_input=file_bytes,
                file_name=document.file_name,
                file_type=document.file_type,
                course_code=course_code,
                course_name=course_name,
            )

            total_chunks = len(chunk_results)
            logger.info(f"[Celery Ingestion] Phân đoạn thành công: {total_chunks} chunks")

            if total_chunks == 0:
                document.status = IngestStatus.COMPLETED
                document.chunks_count = 0
                db.commit()
                return {
                    "document_id": document_id,
                    "status": "COMPLETED",
                    "chunks_count": 0,
                    "file_name": document.file_name,
                    "message": "Tài liệu rỗng, không có văn bản",
                }

            # 5. Vector hóa ngữ nghĩa theo lô (batch_size=16) qua Ollama
            logger.info(f"[Celery Ingestion] Đang gửi {total_chunks} chunks sang Ollama để sinh vector...")
            enriched_texts = [c.enriched_text for c in chunk_results]
            vectors = ollama_service.get_embeddings_batch(enriched_texts, batch_size=16)

            # 6. Đóng gói dữ liệu điểm nạp vào Qdrant
            points_data: List[Dict[str, Any]] = []
            db_chunks: List[DocumentChunk] = []

            for idx, (chunk, vec) in enumerate(zip(chunk_results, vectors)):
                point_id = str(uuid.uuid4())
                points_data.append(
                    {
                        "id": point_id,
                        "vector": vec,
                        "document_id": document_id,
                        "course_id": document.course_id or "",
                        "page_number": chunk.page_number,
                        "chunk_text": chunk.chunk_text,
                        "enriched_text": chunk.enriched_text,
                        "metadata": {
                            "chunk_index": chunk.chunk_index,
                            "file_name": document.file_name,
                            **chunk.metadata,
                        },
                    }
                )

                db_chunks.append(
                    DocumentChunk(
                        id=str(uuid.uuid4()),
                        document_id=document_id,
                        chunk_index=chunk.chunk_index,
                        page_number=chunk.page_number,
                        chunk_text=chunk.chunk_text,
                        qdrant_point_id=point_id,
                    )
                )

            # 7. Lưu vector vào Qdrant
            logger.info(f"[Celery Ingestion] Đang nạp {len(points_data)} vectors vào Qdrant...")
            vector_store_service.upsert_chunks(points_data)

            # 8. Lưu metadata chunks vào PostgreSQL và cập nhật trạng thái COMPLETED
            db.add_all(db_chunks)
            document.status = IngestStatus.COMPLETED
            document.chunks_count = total_chunks
            document.error_message = None
            db.commit()

            logger.info(f"[Celery Ingestion] Nạp tài liệu thành công: {document_id} ({total_chunks} chunks)")

            return {
                "document_id": document_id,
                "status": "COMPLETED",
                "chunks_count": total_chunks,
                "file_name": document.file_name,
                "message": "Nạp tài liệu thành công",
            }

        except Exception as exc:
            logger.error(f"[Celery Ingestion Error] Xử lý tài liệu {document_id} thất bại: {exc}", exc_info=True)
            db.rollback()
            document.status = IngestStatus.FAILED
            document.error_message = str(exc)
            db.commit()

            return {
                "document_id": document_id,
                "status": "FAILED",
                "chunks_count": 0,
                "error": str(exc),
                "message": "Nạp tài liệu thất bại",
            }
