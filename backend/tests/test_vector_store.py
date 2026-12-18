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
    assert service.host == settings.QDRANT_HOST
    assert service.port == settings.QDRANT_PORT


def test_ensure_collection_exists_creates_when_missing():
    """Kiểm tra tự động tạo collection mới nếu chưa tồn tại."""
    from unittest.mock import MagicMock
    from qdrant_client import models

    service = VectorStoreService()
    service.client = MagicMock()
    service.client.collection_exists.return_value = False

    success = service.ensure_collection_exists()

    assert success is True
    service.client.collection_exists.assert_called_once_with(service.collection_name)
    service.client.create_collection.assert_called_once()
    call_kwargs = service.client.create_collection.call_args[1]
    assert call_kwargs["collection_name"] == service.collection_name
    vectors_config = call_kwargs["vectors_config"]
    assert isinstance(vectors_config, models.VectorParams)
    assert vectors_config.size == service.vector_size
    assert vectors_config.distance == models.Distance.COSINE


def test_ensure_collection_exists_skips_when_already_exists():
    """Kiểm tra không tạo lại nếu collection đã tồn tại."""
    from unittest.mock import MagicMock

    service = VectorStoreService()
    service.client = MagicMock()
    service.client.collection_exists.return_value = True

    success = service.ensure_collection_exists()

    assert success is True
    service.client.collection_exists.assert_called_once_with(service.collection_name)
    service.client.create_collection.assert_not_called()


def test_upsert_chunks_success():
    """Kiểm tra đóng gói PointStruct và đẩy vector vào Qdrant."""
    from unittest.mock import MagicMock
    from qdrant_client import models

    service = VectorStoreService()
    service.client = MagicMock()

    sample_chunks = [
        {
            "id": "c1111111-1111-1111-1111-111111111111",
            "vector": [0.1] * 768,
            "document_id": "doc-01",
            "course_id": "IT3020",
            "page_number": 3,
            "chunk_text": "Cây nhị phân tìm kiếm BST",
            "enriched_text": "[Tai lieu: DSA | Trang: 3]\n---\nCây nhị phân tìm kiếm BST",
            "metadata": {"file_name": "dsa.pdf"},
        },
        {
            "id": "c2222222-2222-2222-2222-222222222222",
            "vector": [0.2] * 768,
            "document_id": "doc-01",
            "course_id": "IT3020",
            "page_number": 4,
            "chunk_text": "Cây AVL và phép quay",
            "enriched_text": "[Tai lieu: DSA | Trang: 4]\n---\nCây AVL và phép quay",
        },
    ]

    count = service.upsert_chunks(sample_chunks)

    assert count == 2
    service.client.upsert.assert_called_once()
    call_kwargs = service.client.upsert.call_args[1]
    assert call_kwargs["collection_name"] == service.collection_name
    points = call_kwargs["points"]
    assert len(points) == 2
    assert isinstance(points[0], models.PointStruct)
    assert points[0].id == "c1111111-1111-1111-1111-111111111111"
    assert points[0].payload["course_id"] == "IT3020"
    assert points[0].payload["page_number"] == 3
    assert points[0].payload["file_name"] == "dsa.pdf"


def test_upsert_chunks_empty_list():
    """Kiểm tra danh sách rỗng thì trả về 0 và không gọi client.upsert."""
    from unittest.mock import MagicMock

    service = VectorStoreService()
    service.client = MagicMock()

    count = service.upsert_chunks([])

    assert count == 0
    service.client.upsert.assert_not_called()


def test_search_similar_chunks_without_filter():
    """Kiểm tra tìm kiếm tương đồng khi không có bộ lọc môn học."""
    from unittest.mock import MagicMock

    service = VectorStoreService()
    service.client = MagicMock()

    # Giả lập kết quả trả về từ Qdrant
    mock_point = MagicMock()
    mock_point.id = "chunk-abc"
    mock_point.score = 0.89
    mock_point.payload = {
        "document_id": "doc-1",
        "course_id": "CS101",
        "page_number": 10,
        "chunk_text": "Giải thuật Dijkstra tìm đường đi ngắn nhất",
        "author": "Nguyen Van A",
    }
    service.client.search.return_value = [mock_point]

    query_vec = [0.05] * 768
    results = service.search_similar_chunks(query_vector=query_vec, top_k=3, score_threshold=0.6)

    assert len(results) == 1
    assert isinstance(results[0], ScoredChunkResult)
    assert results[0].chunk_id == "chunk-abc"
    assert results[0].score == 0.89
    assert results[0].chunk_text == "Giải thuật Dijkstra tìm đường đi ngắn nhất"
    assert results[0].metadata["author"] == "Nguyen Van A"

    service.client.search.assert_called_once_with(
        collection_name=service.collection_name,
        query_vector=query_vec,
        limit=3,
        score_threshold=0.6,
        query_filter=None,
    )


def test_search_similar_chunks_with_course_filter():
    """Kiểm tra tìm kiếm tương đồng có lọc theo môn học (course_id)."""
    from unittest.mock import MagicMock
    from qdrant_client import models

    service = VectorStoreService()
    service.client = MagicMock()
    service.client.search.return_value = []

    query_vec = [0.1] * 768
    service.search_similar_chunks(query_vector=query_vec, course_id="IT3020")

    service.client.search.assert_called_once()
    call_kwargs = service.client.search.call_args[1]
    assert call_kwargs["collection_name"] == service.collection_name
    assert call_kwargs["limit"] == 5  # default top_k
    assert call_kwargs["score_threshold"] == 0.5  # default score_threshold

    q_filter = call_kwargs["query_filter"]
    assert isinstance(q_filter, models.Filter)
    assert len(q_filter.must) == 1
    condition = q_filter.must[0]
    assert condition.key == "course_id"
    assert condition.match.value == "IT3020"


def test_delete_chunks_by_document():
    """Kiểm tra xóa toàn bộ chunks thuộc một document_id."""
    from unittest.mock import MagicMock
    from qdrant_client import models

    service = VectorStoreService()
    service.client = MagicMock()

    result = service.delete_chunks_by_document("doc-to-delete")

    assert result is True
    service.client.delete.assert_called_once()
    call_kwargs = service.client.delete.call_args[1]
    assert call_kwargs["collection_name"] == service.collection_name

    points_selector = call_kwargs["points_selector"]
    assert isinstance(points_selector, models.FilterSelector)
    filter_obj = points_selector.filter
    assert isinstance(filter_obj, models.Filter)
    assert len(filter_obj.must) == 1
    condition = filter_obj.must[0]
    assert condition.key == "document_id"
    assert condition.match.value == "doc-to-delete"
