import uuid
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List
from qdrant_client import QdrantClient, models
from app.core.config import settings


@dataclass
class ScoredChunkResult:
    """Đại diện cho 1 đoạn văn bản tìm thấy sau khi search ngữ nghĩa trên Qdrant."""
    chunk_id: str
    document_id: str
    course_id: str
    page_number: int
    chunk_text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


class VectorStoreService:
    """Dịch vụ kết nối và quản trị Vector Database Qdrant."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        collection_name: Optional[str] = None,
        vector_size: int = 768,
        client: Optional[QdrantClient] = None,
    ):
        self.host = host or settings.QDRANT_HOST
        self.port = port or settings.QDRANT_PORT
        self.collection_name = collection_name or settings.QDRANT_COLLECTION_NAME
        self.vector_size = vector_size
        self._client = client

    @property
    def client(self) -> QdrantClient:
        """Khởi tạo kết nối Qdrant Client theo cơ chế Lazy Loading để tối ưu hiệu năng."""
        if self._client is None:
            self._client = QdrantClient(host=self.host, port=self.port, check_compatibility=False)
        return self._client

    @client.setter
    def client(self, value: QdrantClient):
        self._client = value

    def ensure_collection_exists(self) -> bool:
        """
        Tự động kiểm tra và tạo collection trên Qdrant nếu chưa tồn tại.
        Sử dụng kích thước vector_size (768) và độ đo Cosine.
        """
        try:
            if not self.client.collection_exists(self.collection_name):
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=models.VectorParams(
                        size=self.vector_size,
                        distance=models.Distance.COSINE,
                    ),
                )
                print(f"[Qdrant] Đã khởi tạo collection thành công: {self.collection_name}")
            return True
        except Exception as e:
            print(f"[Qdrant Error] Không thể kiểm tra/khởi tạo collection: {e}")
            raise e

    def upsert_chunks(self, chunks_data: List[Dict[str, Any]]) -> int:
        """
        Lưu danh sách vector cùng metadata vào Qdrant.
        Mỗi item trong chunks_data bao gồm:
        - id: UUID chuỗi (tùy chọn, tự sinh nếu thiếu)
        - vector: List[float] 768 chiều
        - document_id: ID tài liệu
        - course_id: Mã môn học
        - page_number: Số trang
        - chunk_text: Nội dung văn bản thuần
        - enriched_text: Nội dung đã tiêm context header
        - metadata: Các thông tin bổ sung (tên file, author...)
        """
        if not chunks_data:
            return 0

        self.ensure_collection_exists()

        points = []
        for item in chunks_data:
            point_id = item.get("id") or str(uuid.uuid4())
            payload = {
                "document_id": item.get("document_id", ""),
                "course_id": item.get("course_id", ""),
                "page_number": item.get("page_number", 1),
                "chunk_text": item.get("chunk_text", ""),
                "enriched_text": item.get("enriched_text", ""),
                **(item.get("metadata") or {}),
            }
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector=item["vector"],
                    payload=payload,
                )
            )

        self.client.upsert(
            collection_name=self.collection_name,
            points=points,
        )
        return len(points)


# Singleton instance
vector_store_service = VectorStoreService()
