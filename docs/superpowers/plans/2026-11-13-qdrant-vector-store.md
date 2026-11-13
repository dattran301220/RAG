# Qdrant Vector Store Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Xây dựng module `VectorStoreService` kết nối Qdrant Vector DB để lưu trữ, lập chỉ mục và tìm kiếm ngữ nghĩa các đoạn tài liệu học thuật (chunks) có kèm metadata filtering theo môn học.

**Architecture:** Tạo wrapper service `VectorStoreService` dựa trên SDK `qdrant-client`. Service tự động đảm bảo collection `academic_knowledge` tồn tại với độ đo Cosine (vector dimension 768 cho `nomic-embed-text`), cung cấp hàm upsert batch theo `PointStruct`, hàm search tương đồng hỗ trợ filter metadata `course_id`, và hàm delete theo `document_id`.

**Tech Stack:** Python 3.11+, `qdrant-client>=1.9.1`, `pytest`, `unittest.mock`.

**Spec:** Theo yêu cầu đề tài RAG học thuật và kiến trúc tại `README.md` & `PLAN.md`: Bộ 3 tầng lưu trữ yêu cầu Vector DB (Qdrant) quản lý embedding vector kèm payload (`document_id`, `course_id`, `file_name`, `page_number`, `chunk_text`, `enriched_text`) phục vụ Source Citations.

## Global Constraints

- Kích thước vector mặc định: `vector_size = 768` (chuẩn mô hình `nomic-embed-text` trong `config.py`), khoảng cách đo: `Distance.COSINE`.
- Tên collection lấy từ cấu hình: `settings.QDRANT_COLLECTION_NAME` (mặc định: `academic_knowledge`).
- Mọi hàm tương tác với Qdrant phải xử lý ngoại lệ mạng nhẹ nhàng, không làm sập ứng dụng.
- File triển khai chính: `backend/app/services/vector_store.py`.
- Toàn bộ test suite không yêu cầu container Qdrant thật đang chạy (sử dụng mock client hoặc in-memory client).

## Review Focus

1. **Collection đã tồn tại:** Khi gọi `ensure_collection_exists()`, nếu collection đã có thì không ném exception mà tiếp tục bình thường.
2. **Payload thiếu trường:** Khi upsert chunk, đảm bảo mọi trường metadata thiết yếu (`document_id`, `course_id`, `page_number`, `chunk_text`, `enriched_text`) đều được đưa vào payload của Qdrant Point.
3. **Filter theo Course ID:** Khi thực hiện `search_similar_chunks()`, nếu truyền `course_id` thì phải tạo `models.Filter` chính xác; nếu `course_id=None` thì tìm kiếm trên toàn bộ tài liệu.
4. **Xóa theo Document ID:** `delete_chunks_by_document(document_id)` phải lọc đúng `FieldCondition(key="document_id", match=MatchValue(value=document_id))` để xóa sạch các điểm thuộc tài liệu đó.
5. **Độ tương đồng (Score Threshold):** Trả về kết quả kèm `score` tương đồng để RAG Engine sau này quyết định trích dẫn hay loại bỏ đoạn nhiễu.

---

### Task 1: Cài đặt thư viện `qdrant-client` & Định nghĩa Data Structures cho Vector Search

**Files:**
- Create: `backend/app/services/vector_store.py`
- Create: `backend/tests/test_vector_store.py`

**Interfaces:**
- Produces:
  - `ScoredChunkResult(chunk_id: str, document_id: str, course_id: str, page_number: int, chunk_text: str, score: float, metadata: dict)`

- [ ] **Step 1: Cài đặt thư viện `qdrant-client`**

Run: `python -m pip install qdrant-client`

- [ ] **Step 2: Viết failing test cho `ScoredChunkResult` và cấu trúc khởi tạo `VectorStoreService`**

Trong `backend/tests/test_vector_store.py`:
```python
import pytest
from app.services.vector_store import ScoredChunkResult, VectorStoreService
from app.core.config import settings


def test_scored_chunk_result_dataclass():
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
    assert result.score == 0.88
    assert result.page_number == 5


def test_vector_store_service_init():
    service = VectorStoreService()
    assert service.collection_name == settings.QDRANT_COLLECTION_NAME
    assert service.vector_size == 768
```

- [ ] **Step 3: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_vector_store.py -v`
Expected: FAIL do chưa có module `app.services.vector_store`.

- [ ] **Step 4: Cài đặt `ScoredChunkResult` và `VectorStoreService.__init__`**

Trong `backend/app/services/vector_store.py`:
Định nghĩa dataclass `ScoredChunkResult` và class `VectorStoreService` khởi tạo `QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)`.

- [ ] **Step 5: Chạy lại test để xác nhận PASS**

Run: `pytest backend/tests/test_vector_store.py -v`
Expected: PASS cả 2 tests.

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/vector_store.py backend/tests/test_vector_store.py
git commit -m "feat(vector_store): setup qdrant client init and scored result model"
```

---

### Task 2: Cài đặt `ensure_collection_exists()` & `upsert_chunks()`

**Files:**
- Modify: `backend/app/services/vector_store.py`
- Modify: `backend/tests/test_vector_store.py`

**Interfaces:**
- Produces:
  - `VectorStoreService.ensure_collection_exists() -> bool`
  - `VectorStoreService.upsert_chunks(chunks_data: list[dict]) -> int`

- [ ] **Step 1: Viết failing test cho `ensure_collection_exists` và `upsert_chunks`**

Trong `backend/tests/test_vector_store.py`:
Mock các phương thức `client.get_collections()`, `client.create_collection()`, và `client.upsert()`.

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_vector_store.py -k "ensure or upsert" -v`
Expected: FAIL do các phương thức chưa được cài đặt.

- [ ] **Step 3: Cài đặt logic tạo collection và upsert batch**

Trong `backend/app/services/vector_store.py`:
- `ensure_collection_exists`: Kiểm tra nếu `settings.QDRANT_COLLECTION_NAME` chưa có trong danh sách collection, gọi `create_collection(vectors_config=VectorParams(size=768, distance=Distance.COSINE))`.
- `upsert_chunks`: Nhận danh sách chunks (gồm vector, text, page_number, course_id...), đóng gói thành danh sách `PointStruct`, gọi `client.upsert(collection_name, points=...)`.

- [ ] **Step 4: Chạy test để xác nhận PASS**

Run: `pytest backend/tests/test_vector_store.py -k "ensure or upsert" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/vector_store.py backend/tests/test_vector_store.py
git commit -m "feat(vector_store): implement ensure_collection_exists and upsert_chunks"
```

---

### Task 3: Cài đặt Tìm kiếm tương đồng `search_similar_chunks()` & Xóa `delete_chunks_by_document()`

**Files:**
- Modify: `backend/app/services/vector_store.py`
- Modify: `backend/tests/test_vector_store.py`

**Interfaces:**
- Produces:
  - `VectorStoreService.search_similar_chunks(query_vector: list[float], course_id: Optional[str] = None, top_k: int = 5, score_threshold: float = 0.5) -> list[ScoredChunkResult]`
  - `VectorStoreService.delete_chunks_by_document(document_id: str) -> bool`

- [ ] **Step 1: Viết failing test cho tìm kiếm có/không có filter và xóa vector**

Trong `backend/tests/test_vector_store.py`:
Mock `client.search()` trả về các điểm có score và payload; kiểm tra `Filter` được tạo đúng khi có `course_id`.
Mock `client.delete()` kiểm tra gọi đúng `Filter(must=[FieldCondition(key="document_id", ...)])`.

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_vector_store.py -k "search or delete" -v`
Expected: FAIL do chưa có 2 hàm này.

- [ ] **Step 3: Cài đặt `search_similar_chunks` và `delete_chunks_by_document`**

Trong `backend/app/services/vector_store.py`:
- `search_similar_chunks`: Tạo `query_filter` nếu `course_id` được truyền vào, gọi `client.search()`, lọc theo `score_threshold`, map sang danh sách `ScoredChunkResult`.
- `delete_chunks_by_document`: Tạo `models.Filter` theo `document_id`, gọi `client.delete()`.
- Tạo singleton `vector_store_service = VectorStoreService()`.

- [ ] **Step 4: Chạy toàn bộ test suite của vector store**

Run: `pytest backend/tests/test_vector_store.py -v`
Expected: PASS 100% tests.

- [ ] **Step 5: Kiểm tra linting Flake8**

Run: `flake8 backend/app/services/vector_store.py backend/tests/test_vector_store.py --max-line-length=120`
Expected: 0 lỗi linter.

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/vector_store.py backend/tests/test_vector_store.py
git commit -m "feat(vector_store): implement similarity search with metadata filter and delete"
```

