from unittest.mock import MagicMock
from app.services.llm_provider import OllamaService
from app.core.config import settings


def test_ollama_service_init():
    """Kiểm tra khởi tạo OllamaService với cấu hình mặc định."""
    service = OllamaService()
    assert service.base_url == settings.OLLAMA_BASE_URL.rstrip("/")
    assert service.embed_model == settings.OLLAMA_EMBED_MODEL
    assert service.llm_model == settings.OLLAMA_LLM_MODEL
    assert service.timeout == 60.0


def test_get_embedding_success():
    """Kiểm tra trích xuất vector 768 chiều từ 1 đoạn văn bản."""
    service = OllamaService()
    service.client = MagicMock()

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "embeddings": [[0.05] * 768]
    }
    service.client.post.return_value = mock_response

    vector = service.get_embedding("Cây nhị phân tìm kiếm BST")

    assert len(vector) == 768
    assert vector[0] == 0.05
    service.client.post.assert_called_once()
    call_args = service.client.post.call_args
    assert call_args[0][0] == "/api/embed"
    assert call_args[1]["json"]["model"] == settings.OLLAMA_EMBED_MODEL
    assert call_args[1]["json"]["input"] == "Cây nhị phân tìm kiếm BST"


def test_get_embedding_empty_text():
    """Kiểm tra văn bản rỗng thì trả về mảng rỗng và không gọi API."""
    service = OllamaService()
    service.client = MagicMock()

    vector = service.get_embedding("   ")

    assert vector == []
    service.client.post.assert_not_called()


def test_get_embeddings_batch_success():
    """Kiểm tra cơ chế chia nhóm (batching) khi gửi danh sách nhiều văn bản."""
    service = OllamaService()
    service.client = MagicMock()

    # Giả lập trả về 2 vector cho batch 1 và 1 vector cho batch 2
    resp1 = MagicMock()
    resp1.status_code = 200
    resp1.json.return_value = {"embeddings": [[0.1] * 768, [0.2] * 768]}

    resp2 = MagicMock()
    resp2.status_code = 200
    resp2.json.return_value = {"embeddings": [[0.3] * 768]}

    service.client.post.side_effect = [resp1, resp2]

    texts = ["Đoạn văn 1", "Đoạn văn 2", "Đoạn văn 3"]
    vectors = service.get_embeddings_batch(texts, batch_size=2)

    assert len(vectors) == 3
    assert vectors[0][0] == 0.1
    assert vectors[1][0] == 0.2
    assert vectors[2][0] == 0.3
    # Vì có 3 phần tử và batch_size=2 nên phải gọi API 2 lần
    assert service.client.post.call_count == 2


def test_generate_success():
    """Kiểm tra gọi sinh câu trả lời đồng bộ từ Ollama."""
    service = OllamaService()
    service.client = MagicMock()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "response": "Cây AVL là cây nhị phân tìm kiếm tự cân bằng."
    }
    service.client.post.return_value = mock_resp

    answer = service.generate(
        prompt="Cây AVL là gì?",
        system_prompt="Bạn là trợ lý học thuật."
    )

    assert answer == "Cây AVL là cây nhị phân tìm kiếm tự cân bằng."
    service.client.post.assert_called_once()
    call_args = service.client.post.call_args
    assert call_args[0][0] == "/api/generate"
    payload = call_args[1]["json"]
    assert payload["model"] == settings.OLLAMA_LLM_MODEL
    assert payload["prompt"] == "Cây AVL là gì?"
    assert payload["system"] == "Bạn là trợ lý học thuật."
    assert payload["stream"] is False


def test_generate_empty_prompt():
    """Kiểm tra prompt rỗng thì trả về chuỗi rỗng và không gọi API."""
    service = OllamaService()
    service.client = MagicMock()

    answer = service.generate("   ")

    assert answer == ""
    service.client.post.assert_not_called()


def test_generate_stream_success():
    """Kiểm tra sinh câu trả lời dạng stream từng token theo thời gian thực."""
    import json
    from unittest.mock import MagicMock

    service = OllamaService()
    service.client = MagicMock()

    # Giả lập các dòng JSON trả về từ Ollama khi stream=True
    stream_lines = [
        json.dumps({"response": "Cây", "done": False}),
        json.dumps({"response": " AVL", "done": False}),
        json.dumps({"response": " cân bằng.", "done": True}),
    ]

    mock_response = MagicMock()
    mock_response.iter_lines.return_value = iter(stream_lines)

    # Giả lập context manager: with client.stream(...) as response:
    mock_stream_ctx = MagicMock()
    mock_stream_ctx.__enter__.return_value = mock_response
    mock_stream_ctx.__exit__.return_value = None
    service.client.stream.return_value = mock_stream_ctx

    tokens = list(service.generate_stream(prompt="Cây AVL là gì?"))

    assert tokens == ["Cây", " AVL", " cân bằng."]
    assert "".join(tokens) == "Cây AVL cân bằng."

    service.client.stream.assert_called_once()
    call_args = service.client.stream.call_args
    assert call_args[0][0] == "POST"
    assert call_args[0][1] == "/api/generate"
    payload = call_args[1]["json"]
    assert payload["model"] == settings.OLLAMA_LLM_MODEL
    assert payload["prompt"] == "Cây AVL là gì?"
    assert payload["stream"] is True
