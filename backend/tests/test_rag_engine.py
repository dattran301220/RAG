from unittest.mock import patch
from app.services.rag_engine import RAGEngine
from app.services.vector_store import ScoredChunkResult


def test_rag_engine_init():
    """Kiểm tra khởi tạo RAGEngine với các tham số mặc định hợp lý."""
    engine = RAGEngine()
    assert engine.top_k == 5
    assert engine.score_threshold == 0.45
    assert "học thuật" in engine.system_prompt.lower() or "giáo trình" in engine.system_prompt.lower()


def test_build_academic_prompt_with_chunks():
    """Kiểm tra ghép nối các đoạn trích dẫn vào prompt học thuật theo đúng format."""
    engine = RAGEngine()

    mock_chunk_1 = ScoredChunkResult(
        chunk_id="chunk-1",
        document_id="doc-1",
        course_id="IT3020",
        page_number=15,
        chunk_text="Cây AVL là cây nhị phân tìm kiếm tự cân bằng.",
        score=0.88,
        metadata={"file_name": "giao_trinh_dsa.pdf"},
    )
    mock_chunk_2 = ScoredChunkResult(
        chunk_id="chunk-2",
        document_id="doc-1",
        course_id="IT3020",
        page_number=18,
        chunk_text="Phép quay kép LR áp dụng khi nút con trái bị lệch phải.",
        score=0.82,
        metadata={"file_name": "giao_trinh_dsa.pdf"},
    )

    prompt = engine.build_academic_prompt(
        question="Phép quay LR dùng khi nào?",
        chunks=[mock_chunk_1, mock_chunk_2],
    )

    assert "Phép quay LR dùng khi nào?" in prompt
    assert "giao_trinh_dsa.pdf" in prompt
    assert "Trang 15" in prompt or "Trang: 15" in prompt
    assert "Phép quay kép LR áp dụng" in prompt
    assert "TÀI LIỆU THAM KHẢO" in prompt or "NGỮ CẢNH" in prompt


def test_build_academic_prompt_empty_chunks():
    """Kiểm tra khi không tìm thấy đoạn trích nào phù hợp trong kho kiến thức."""
    engine = RAGEngine()
    prompt = engine.build_academic_prompt(
        question="Thuyết tương đối rộng là gì?",
        chunks=[],
    )
    assert "Thuyết tương đối rộng là gì?" in prompt
    assert "không tìm thấy" in prompt.lower() or "không có tài liệu" in prompt.lower()


@patch("app.services.rag_engine.ollama_service")
@patch("app.services.rag_engine.vector_store_service")
def test_retrieve_citations(mock_vector_store, mock_ollama):
    """Kiểm tra quy trình truy xuất vector và bóc tách metadata trích dẫn (citations)."""
    engine = RAGEngine()

    mock_ollama.get_embedding.return_value = [0.05] * 768
    mock_vector_store.search_similar_chunks.return_value = [
        ScoredChunkResult(
            chunk_id="c1",
            document_id="doc-1",
            course_id="CS101",
            page_number=42,
            chunk_text="Giải thuật tìm kiếm nhị phân có độ phức tạp O(log n).",
            score=0.91,
            metadata={"file_name": "algorithms.pdf"},
        )
    ]

    chunks, citations = engine.retrieve_context(
        question="Độ phức tạp của binary search?",
        course_id="CS101",
    )

    assert len(chunks) == 1
    assert len(citations) == 1
    assert citations[0]["document_id"] == "doc-1"
    assert citations[0]["file_name"] == "algorithms.pdf"
    assert citations[0]["page_number"] == 42
    assert citations[0]["score"] == 0.91
    assert "O(log n)" in citations[0]["chunk_text"]

    mock_ollama.get_embedding.assert_called_once_with("Độ phức tạp của binary search?")
    mock_vector_store.search_similar_chunks.assert_called_once()


@patch("app.services.rag_engine.ollama_service")
@patch("app.services.rag_engine.vector_store_service")
def test_query_stream_success(mock_vector_store, mock_ollama):
    """Kiểm tra luồng hỏi đáp streaming trả về đúng citations và token generator."""
    engine = RAGEngine()

    mock_ollama.get_embedding.return_value = [0.05] * 768
    mock_vector_store.search_similar_chunks.return_value = [
        ScoredChunkResult(
            chunk_id="c1",
            document_id="doc-1",
            course_id="IT3020",
            page_number=10,
            chunk_text="Định nghĩa cây nhị phân.",
            score=0.85,
            metadata={"file_name": "dsa.pdf"},
        )
    ]

    # Giả lập Ollama sinh từng từ
    mock_ollama.generate_stream.return_value = iter(["Cây", " nhị", " phân", " là..."])

    citations, token_stream = engine.query_stream(
        question="Cây nhị phân là gì?",
        course_id="IT3020",
    )

    assert len(citations) == 1
    assert citations[0]["file_name"] == "dsa.pdf"

    tokens = list(token_stream)
    assert tokens == ["Cây", " nhị", " phân", " là..."]
    assert "".join(tokens) == "Cây nhị phân là..."
    mock_ollama.generate_stream.assert_called_once()


@patch("app.services.rag_engine.ollama_service")
@patch("app.services.rag_engine.vector_store_service")
def test_query_sync_success(mock_vector_store, mock_ollama):
    """Kiểm tra luồng hỏi đáp đồng bộ trả về kết quả hoàn chỉnh trong dictionary."""
    engine = RAGEngine()

    mock_ollama.get_embedding.return_value = [0.05] * 768
    mock_vector_store.search_similar_chunks.return_value = []
    mock_ollama.generate.return_value = "Xin lỗi, tài liệu giáo trình không có thông tin về vấn đề này."

    result = engine.query(question="Thời tiết hôm nay thế nào?")

    assert result["answer"] == "Xin lỗi, tài liệu giáo trình không có thông tin về vấn đề này."
    assert result["citations"] == []
    mock_ollama.generate.assert_called_once()
