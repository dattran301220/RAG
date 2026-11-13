from dataclasses import dataclass, field
from typing import Dict, Any, Optional
from qdrant_client import QdrantClient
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
    ):
        self.host = host or settings.QDRANT_HOST
        self.port = port or settings.QDRANT_PORT
        self.collection_name = collection_name or settings.QDRANT_COLLECTION_NAME
        self.vector_size = vector_size

        # Khởi tạo Qdrant Client (check_compatibility=False để tránh timeout kiểm tra phiên bản)
        self.client = QdrantClient(host=self.host, port=self.port, check_compatibility=False)


# Singleton instance
vector_store_service = VectorStoreService()
