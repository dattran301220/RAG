import json
import httpx
from typing import List, Optional, Dict, Any, Iterator
from app.core.config import settings


class OllamaService:
    """Dịch vụ kết nối với Ollama để tạo Vector Embedding và sinh câu trả lời LLM."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        embed_model: Optional[str] = None,
        llm_model: Optional[str] = None,
        timeout: float = 60.0,
    ):
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.embed_model = embed_model or settings.OLLAMA_EMBED_MODEL
        self.llm_model = llm_model or settings.OLLAMA_LLM_MODEL
        self.timeout = timeout
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        """Khởi tạo HTTP Client theo cơ chế Lazy Loading."""
        if self._client is None:
            self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout)
        return self._client

    @client.setter
    def client(self, value: httpx.Client):
        self._client = value

    def get_embedding(self, text: str) -> List[float]:
        """
        Gửi 1 chuỗi văn bản lên Ollama để trích xuất vector embedding (768 chiều).
        Sử dụng endpoint chuẩn `/api/embed`.
        """
        clean_text = text.strip() if text else ""
        if not clean_text:
            return []

        payload: Dict[str, Any] = {
            "model": self.embed_model,
            "input": clean_text,
        }

        response = self.client.post("/api/embed", json=payload)
        response.raise_for_status()
        data = response.json()

        # Ollama /api/embed trả về danh sách các vector trong trường "embeddings"
        embeddings = data.get("embeddings", [])
        if embeddings and len(embeddings) > 0:
            return embeddings[0]

        # Tương thích ngược nếu Ollama bản cũ trả về trường "embedding"
        if "embedding" in data:
            return data["embedding"]

        return []

    def get_embeddings_batch(self, texts: List[str], batch_size: int = 16) -> List[List[float]]:
        """
        Trích xuất vector cho nhiều đoạn văn bản theo từng nhóm (batch)
        để tối ưu tốc độ và không gây nghẽn bộ nhớ Ollama.
        """
        if not texts:
            return []

        all_embeddings: List[List[float]] = []

        for i in range(0, len(texts), batch_size):
            batch = [t.strip() for t in texts[i:i + batch_size]]
            payload: Dict[str, Any] = {
                "model": self.embed_model,
                "input": batch,
            }

            response = self.client.post("/api/embed", json=payload)
            response.raise_for_status()
            data = response.json()

            embeddings = data.get("embeddings", [])
            all_embeddings.extend(embeddings)

        return all_embeddings

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
    ) -> str:
        """
        Sinh câu trả lời hoàn chỉnh từ mô hình LLM (đồng bộ, non-streaming).
        """
        clean_prompt = prompt.strip() if prompt else ""
        if not clean_prompt:
            return ""

        payload: Dict[str, Any] = {
            "model": self.llm_model,
            "prompt": clean_prompt,
            "stream": False,
        }
        if system_prompt:
            payload["system"] = system_prompt

        response = self.client.post("/api/generate", json=payload)
        response.raise_for_status()
        data = response.json()
        return data.get("response", "")

    def generate_stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
    ) -> Iterator[str]:
        """
        Sinh câu trả lời dạng stream từng token theo thời gian thực (generator).
        """
        clean_prompt = prompt.strip() if prompt else ""
        if not clean_prompt:
            return

        payload: Dict[str, Any] = {
            "model": self.llm_model,
            "prompt": clean_prompt,
            "stream": True,
        }
        if system_prompt:
            payload["system"] = system_prompt

        with self.client.stream("POST", "/api/generate", json=payload) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        yield token
                    if chunk.get("done", False):
                        break
                except json.JSONDecodeError:
                    continue


# Khởi tạo singleton instance dùng chung toàn hệ thống (timeout 180s cho model LLM nặng)
ollama_service = OllamaService(timeout=180.0)
