import uuid
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List
import httpx
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse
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
            self._client = QdrantClient(host=self.host, port=self.port)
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

    def search_similar_chunks(
        self,
        query_vector: List[float],
        course_id: Optional[str] = None,
        top_k: int = 5,
        score_threshold: float = 0.5,
    ) -> List[ScoredChunkResult]:
        """
        Tìm kiếm các đoạn văn có độ tương đồng ngữ nghĩa cao nhất với câu hỏi.
        Hỗ trợ lọc metadata theo course_id nếu được cung cấp.
        """
        self.ensure_collection_exists()
        query_filter = None
        if course_id:
            query_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="course_id",
                        match=models.MatchValue(value=course_id),
                    )
                ]
            )

        scored_points: List[Any] = []
        if isinstance(self.client, QdrantClient) and hasattr(self.client, "query_points"):
            try:
                response = self.client.query_points(
                    collection_name=self.collection_name,
                    query=query_vector,
                    limit=top_k,
                    score_threshold=score_threshold,
                    query_filter=query_filter,
                )
                scored_points = response.points
            except UnexpectedResponse as exc:
                if exc.status_code != 404:
                    raise
                # Fallback cho Qdrant server <= v1.9.x (chưa có endpoint /points/query)
                body: Dict[str, Any] = {
                    "vector": query_vector,
                    "limit": top_k,
                    "score_threshold": score_threshold,
                    "with_payload": True,
                }
                if query_filter is not None:
                    body["filter"] = query_filter.model_dump(exclude_none=True)
                res = httpx.post(
                    f"http://{self.host}:{self.port}/collections/{self.collection_name}/points/search",
                    json=body,
                    timeout=30.0,
                )
                res.raise_for_status()
                raw_points = res.json().get("result", [])
                scored_points = [
                    models.ScoredPoint(
                        id=pt["id"],
                        version=pt.get("version", 0),
                        score=pt["score"],
                        payload=pt.get("payload"),
                    )
                    for pt in raw_points
                ]
        else:
            scored_points = self.client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                limit=top_k,
                score_threshold=score_threshold,
                query_filter=query_filter,
            )

        results: List[ScoredChunkResult] = []
        for pt in scored_points:
            payload = pt.payload or {}
            metadata = {
                k: v for k, v in payload.items()
                if k not in {"document_id", "course_id", "page_number", "chunk_text", "enriched_text"}
            }
            results.append(
                ScoredChunkResult(
                    chunk_id=str(pt.id),
                    document_id=payload.get("document_id", ""),
                    course_id=payload.get("course_id", ""),
                    page_number=payload.get("page_number", 1),
                    chunk_text=payload.get("chunk_text", ""),
                    score=float(pt.score),
                    metadata=metadata,
                )
            )
        return results

    def delete_chunks_by_document(self, document_id: str) -> bool:
        """
        Xóa toàn bộ vector chunks thuộc về một tài liệu cụ thể khỏi Qdrant.
        """
        self.ensure_collection_exists()
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
        )
        return True


# Singleton instance
vector_store_service = VectorStoreService()
