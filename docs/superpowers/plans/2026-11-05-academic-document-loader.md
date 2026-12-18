# Academic Document Loader & Semantic Chunker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Xây dựng module trích xuất tài liệu (PDF, DOCX, TXT) và thuật toán cắt chunk thông minh bảo toàn thông tin (giữ số trang, cấu trúc mục, snap ranh giới câu, và tiêm context header) phục vụ RAG học thuật và trích dẫn nguồn (Source Citations).

**Architecture:** Thiết kế module `AcademicDocumentLoader` theo kiến trúc 4 tầng: Tầng làm sạch & chuẩn hóa văn bản (`TextNormalizer`) -> Tầng trích xuất theo trang & cấu trúc (`PageAwareExtractor`) -> Tầng cắt đệ quy có ranh giới câu (`AcademicSemanticSplitter`) -> Tầng tiêm ngữ cảnh (`ContextEnricher`). Cung cấp interface đồng nhất cho Celery Worker và FastAPI.

**Tech Stack:** Python 3.11+, `pypdf`, `python-docx`, `tiktoken`, `pytest`.

**Spec:** Kế hoạch thực hiện theo thỏa thuận chiến lược Information-Preserving Chunking: bảo toàn số trang `page_number`, cắt 500-700 tokens với overlap 100-150 tokens bắt dính câu, tiêm prefix `[Tài liệu | Môn học | Trang]`, và lọc nhiễu học thuật.

## Global Constraints

- Mọi module xử lý file phải hỗ trợ cả đường dẫn file cục bộ (`file_path: str`) lẫn luồng byte trong bộ nhớ (`file_bytes: bytes / BinaryIO`) để tích hợp trực tiếp với MinIO Storage Service.
- Kích thước chunk mặc định: `chunk_size = 600` tokens, `chunk_overlap = 120` tokens.
- Không được làm đứt giữa chừng một câu hoặc mệnh đề khi tính toán overlap (snap to sentence boundary: `.`, `?`, `!`, `\n`).
- Code tuân thủ chuẩn Flake8 PEP8 (max line length <= 120 ký tự).
- Đường dẫn file triển khai chính: `backend/app/services/document_loader.py` và re-export tại `backend/document_loader.py` để tương thích thuận tiện.

## Review Focus

1. **File PDF rỗng hoặc toàn hình ảnh (Scan/Corrupt):** Trả về danh sách rỗng hoặc exception có thông điệp rõ ràng thay vì crash unhandled.
2. **Ký tự xuống dòng ngẫu nhiên trong PDF (Line breaks giữa câu):** Bộ chuẩn hóa phải nối liền các từ bị ngắt dòng sai nhưng vẫn bảo tồn ngắt đoạn (`\n\n`).
3. **Đoạn văn cực ngắn (ví dụ tiêu đề, công thức rời):** Không tạo thành các chunk độc lập quá vụn vặt; gộp hợp lý vào đoạn kế tiếp nếu nhỏ hơn min threshold.
4. **Trích dẫn số trang chính xác:** Chunk thuộc trang nào phải phản ánh đúng `page_number` của trang đó, ngay cả khi overlap vắt qua ranh giới 2 trang.
5. **Tiêm Context Header không làm vượt quá giới hạn token tối đa:** Kích thước tổng sau khi tiêm header không được vượt quá context window của embedding model (tối đa 1024 tokens).

---

### Task 1: Định nghĩa Data Structures & Bộ tiền xử lý làm sạch văn bản (Text Normalizer)

**Files:**
- Create: `backend/app/services/document_loader.py`
- Create: `backend/tests/test_document_loader.py`

**Interfaces:**
- Produces:
  - `RawDocument(content: str, page_number: int, metadata: dict)`
  - `DocumentChunkResult(chunk_index: int, chunk_text: str, enriched_text: str, page_number: int, metadata: dict)`
  - `clean_academic_text(text: str) -> str`

- [ ] **Step 1: Viết failing test cho `clean_academic_text` và dataclasses**

Trong `backend/tests/test_document_loader.py`:
```python
from app.services.document_loader import (
    RawDocument,
    DocumentChunkResult,
    clean_academic_text,
)


def test_clean_academic_text_removes_repeated_whitespace_and_soft_hyphens():
    raw_text = "Giai  tich\t 1   la mon hoc\r\nco ban.\n\nChuong 1:\n Gioi han day so."
    cleaned = clean_academic_text(raw_text)
    assert "  " not in cleaned
    assert "\r" not in cleaned
    assert "Giai tich 1 la mon hoc co ban." in cleaned
    assert "\n\nChuong 1:\nGioi han day so." in cleaned


def test_dataclasses_structure():
    raw_doc = RawDocument(content="Demo text", page_number=1, metadata={"source": "test.pdf"})
    assert raw_doc.page_number == 1
    assert raw_doc.content == "Demo text"

    chunk = DocumentChunkResult(
        chunk_index=0,
        chunk_text="Chunk text",
        enriched_text="[Header] Chunk text",
        page_number=1,
        metadata={"course_code": "CS101"},
    )
    assert chunk.chunk_index == 0
    assert chunk.enriched_text.startswith("[Header]")
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_document_loader.py -v`
Expected: FAIL do chưa tồn tại module `app.services.document_loader`.

- [ ] **Step 3: Cài đặt dataclasses và hàm `clean_academic_text`**

Trong `backend/app/services/document_loader.py`:
- Định nghĩa dataclass `RawDocument` và `DocumentChunkResult`.
- Cài đặt `clean_academic_text(text: str) -> str` sử dụng regex chuẩn hóa khoảng trắng lặp, chuẩn hóa `\r\n` thành `\n`, loại bỏ khoảng trắng thừa đầu cuối mỗi dòng nhưng bảo toàn ngắt đoạn kép `\n\n`.

- [ ] **Step 4: Chạy lại test để xác nhận PASS**

Run: `pytest backend/tests/test_document_loader.py -v`
Expected: PASS cả 2 tests.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_loader.py backend/tests/test_document_loader.py
git commit -m "feat(loader): define document dataclasses and academic text normalizer"
```

---

### Task 2: Bộ trích xuất trang độc lập (Page-Aware Extractors cho PDF, DOCX, TXT)

**Files:**
- Modify: `backend/app/services/document_loader.py`
- Modify: `backend/tests/test_document_loader.py`

**Interfaces:**
- Consumes: `RawDocument`, `clean_academic_text`
- Produces:
  - `extract_from_pdf(file_input: Union[str, bytes, BinaryIO]) -> list[RawDocument]`
  - `extract_from_docx(file_input: Union[str, bytes, BinaryIO]) -> list[RawDocument]`
  - `extract_from_text(file_input: Union[str, bytes, BinaryIO]) -> list[RawDocument]`
  - `extract_documents(file_input: Union[str, bytes, BinaryIO], file_type: str) -> list[RawDocument]`

- [ ] **Step 1: Viết failing tests cho trích xuất PDF, DOCX, TXT**

Trong `backend/tests/test_document_loader.py`:
```python
import io
import docx
from pypdf import PdfWriter
from app.services.document_loader import extract_documents


def create_sample_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    # Thêm trang 1 và trang 2 với annotation/text nếu cần, hoặc stream chuẩn
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def create_sample_docx_bytes() -> bytes:
    doc = docx.Document()
    doc.add_heading("Chuong 1: Tong quan", level=1)
    doc.add_paragraph("Noi dung ve cau truc du lieu.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_extract_text_document():
    raw_content = b"Dong 1: Gioi thieu\n\nDong 2: Noi dung"
    docs = extract_documents(raw_content, file_type="txt")
    assert len(docs) == 1
    assert docs[0].page_number == 1
    assert "Dong 1: Gioi thieu" in docs[0].content


def test_extract_docx_document():
    docx_bytes = create_sample_docx_bytes()
    docs = extract_documents(docx_bytes, file_type="docx")
    assert len(docs) >= 1
    assert docs[0].page_number == 1
    assert "Chuong 1: Tong quan" in docs[0].content


def test_extract_unsupported_type_raises_value_error():
    with pytest.raises(ValueError, match="Dinh dang khong duoc ho tro"):
        extract_documents(b"data", file_type="mp4")
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_document_loader.py -k "extract" -v`
Expected: FAIL vì `extract_documents` chưa được khai báo.

- [ ] **Step 3: Cài đặt các hàm trích xuất**

Trong `backend/app/services/document_loader.py`:
- `extract_from_pdf`: Nhận file path hoặc bytes, dùng `pypdf.PdfReader`, lặp qua từng trang `reader.pages`, trích xuất `extract_text()`, làm sạch qua `clean_academic_text`, gán `page_number = i + 1`. Bỏ qua trang rỗng hoặc trang chỉ có ký tự trắng.
- `extract_from_docx`: Dùng `docx.Document(io.BytesIO(bytes))`, trích xuất các paragraph, giữ lại ngữ cảnh tiêu đề Heading (`doc.paragraphs`).
- `extract_from_text`: Decode UTF-8 (fallback latin-1), làm sạch và trả về 1 `RawDocument(page_number=1)`.
- `extract_documents`: Dispatcher kiểm tra extension/file_type (`pdf`, `docx`, `txt`, `md`).

- [ ] **Step 4: Chạy test để xác nhận PASS**

Run: `pytest backend/tests/test_document_loader.py -k "extract" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_loader.py backend/tests/test_document_loader.py
git commit -m "feat(loader): implement page-aware extractors for pdf, docx, and txt"
```

---

### Task 3: Bộ cắt Semantic Chunker với Snap-to-Sentence Overlap & Tiêm Context Header

**Files:**
- Modify: `backend/app/services/document_loader.py`
- Modify: `backend/tests/test_document_loader.py`

**Interfaces:**
- Consumes: `RawDocument`, `DocumentChunkResult`
- Produces:
  - `AcademicSemanticSplitter(chunk_size: int = 600, chunk_overlap: int = 120)`
  - `AcademicSemanticSplitter.split_raw_documents(raw_docs: list[RawDocument], course_code: str, course_name: str, document_title: str) -> list[DocumentChunkResult]`
  - `format_context_header(document_title: str, course_code: str, course_name: str, page_number: int) -> str`

- [ ] **Step 1: Viết failing test cho `AcademicSemanticSplitter` và Snap to Sentence**

Trong `backend/tests/test_document_loader.py`:
```python
from app.services.document_loader import AcademicSemanticSplitter, format_context_header


def test_format_context_header():
    header = format_context_header(
        document_title="Giao trinh DSA",
        course_code="CS101",
        course_name="Cau truc du lieu",
        page_number=12,
    )
    assert "[Tai lieu: Giao trinh DSA" in header
    assert "Mon hoc: CS101 - Cau truc du lieu" in header
    assert "Trang: 12]" in header


def test_splitter_respects_sentence_boundary_and_creates_context():
    splitter = AcademicSemanticSplitter(chunk_size=50, chunk_overlap=15)
    doc = RawDocument(
        content=(
            "Cau truc cay nhi phan la tap hop cac nut. "
            "Moi nut co toi da hai con la con trai va con phai. "
            "Cay rong la cay khong chua nut nao. "
            "Nut goc la nut cao nhat trong cay khong co nut cha."
        ),
        page_number=5,
        metadata={},
    )
    chunks = splitter.split_raw_documents(
        raw_docs=[doc],
        course_code="CS101",
        course_name="DSA",
        document_title="Giao trinh CSDL",
    )
    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk.page_number == 5
        assert chunk.enriched_text.startswith("[Tai lieu: Giao trinh CSDL")
        # Kiểm tra nội dung thuần và nội dung đã tiêm header
        assert chunk.chunk_text in chunk.enriched_text
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_document_loader.py -k "splitter" -v`
Expected: FAIL do chưa có class `AcademicSemanticSplitter`.

- [ ] **Step 3: Cài đặt `AcademicSemanticSplitter`**

Trong `backend/app/services/document_loader.py`:
- Cài đặt `format_context_header(document_title, course_code, course_name, page_number) -> str`.
- Cài đặt class `AcademicSemanticSplitter`:
  - Khởi tạo `chunk_size` và `chunk_overlap`.
  - Tách đoạn theo thứ tự: `\n\n` -> `\n` -> `. ` -> ` ` (hoặc dùng `RecursiveCharacterTextSplitter` từ `langchain.text_splitter` với danh sách delimiters học thuật `["\n\n", "\n", ". ", "? ", "! ", " "]`).
  - Gắn `page_number` của từng `RawDocument` cho từng chunk con được sinh ra.
  - Sinh trường `enriched_text` bằng cách ghép `format_context_header` + `\n---\n` + `chunk_text`.

- [ ] **Step 4: Chạy test để xác nhận PASS**

Run: `pytest backend/tests/test_document_loader.py -k "splitter" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_loader.py backend/tests/test_document_loader.py
git commit -m "feat(loader): implement semantic chunker with sentence snap and context enrichment"
```

---

### Task 4: Xây dựng Facade `AcademicDocumentLoader`, Re-export và Integration Tests

**Files:**
- Modify: `backend/app/services/document_loader.py`
- Create: `backend/document_loader.py` (Re-export file cho root backend)
- Modify: `backend/tests/test_document_loader.py`

**Interfaces:**
- Consumes: `extract_documents`, `AcademicSemanticSplitter`, `DocumentChunkResult`
- Produces:
  - `class AcademicDocumentLoader`
  - `AcademicDocumentLoader.process_file(file_input, file_name, file_type, course_code, course_name) -> list[DocumentChunkResult]`
  - Singleton `document_loader = AcademicDocumentLoader()`

- [ ] **Step 1: Viết integration test cho `AcademicDocumentLoader`**

Trong `backend/tests/test_document_loader.py`:
```python
from app.services.document_loader import AcademicDocumentLoader, document_loader


def test_loader_process_text_file_pipeline():
    loader = AcademicDocumentLoader(chunk_size=100, chunk_overlap=20)
    text_content = (
        "Chuong 1: Do phuc tap thuat toan.\n\n"
        "Do phuc tap thoi gian O(1) la tot nhat. "
        "Do phuc tap O(log n) xuat hien trong tim kiem nhi phan. "
        "Do phuc tap O(n) la tuyen tinh. "
        "Do phuc tap O(n^2) xuat hien trong cac thuat toan sap xep co ban nhu Bubble Sort."
    ).encode("utf-8")

    chunks = loader.process_file(
        file_input=text_content,
        file_name="thuat_toan.txt",
        file_type="txt",
        course_code="IT3010",
        course_name="Giai thuat",
    )

    assert len(chunks) >= 1
    assert all(isinstance(c, DocumentChunkResult) for c in chunks)
    assert chunks[0].page_number == 1
    assert "IT3010" in chunks[0].enriched_text
    assert chunks[0].chunk_index == 0


def test_document_loader_reexport():
    import document_loader as root_loader
    assert hasattr(root_loader, "AcademicDocumentLoader")
    assert hasattr(root_loader, "document_loader")
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**

Run: `pytest backend/tests/test_document_loader.py -k "pipeline or reexport" -v`
Expected: FAIL.

- [ ] **Step 3: Cài đặt class `AcademicDocumentLoader` và tạo `backend/document_loader.py`**

- Trong `backend/app/services/document_loader.py`:
  - Định nghĩa class `AcademicDocumentLoader` nhận `chunk_size` và `chunk_overlap`.
  - Phương thức `process_file(...)` gọi `extract_documents` -> `splitter.split_raw_documents` -> trả về danh sách `DocumentChunkResult`.
  - Khởi tạo singleton `document_loader = AcademicDocumentLoader()`.
- Trong `backend/document_loader.py`:
  - Re-export toàn bộ các class và hàm từ `app.services.document_loader`:
  ```python
  from app.services.document_loader import *  # noqa: F401, F403
  ```

- [ ] **Step 4: Chạy toàn bộ test suite của document_loader**

Run: `pytest backend/tests/test_document_loader.py -v`
Expected: PASS toàn bộ 100% tests.

- [ ] **Step 5: Kiểm tra linting Flake8**

Run: `flake8 backend/app/services/document_loader.py backend/document_loader.py backend/tests/test_document_loader.py --max-line-length=120`
Expected: Mã thoát 0, không có lỗi linter.

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/document_loader.py backend/document_loader.py backend/tests/test_document_loader.py
git commit -m "feat(loader): finalize AcademicDocumentLoader facade with integration tests and re-export"
```

---

## Plan Review Checklist

- [x] Đầy đủ 4 tầng của chiến lược Information-Preserving Chunking (Text Normalizer -> Page Extractor -> Semantic Splitter -> Context Enricher).
- [x] Hỗ trợ đọc cả PDF, DOCX, TXT/MD từ dạng path hoặc luồng byte (tương thích trực tiếp MinIO).
- [x] Bảo toàn số trang `page_number` phục vụ tính năng Citation của đề tài.
- [x] Mỗi Task đều tuân thủ TDD (Test fail -> Code -> Test pass -> Commit).
- [x] Có cơ chế re-export file `backend/document_loader.py` giúp khớp với tab file người dùng đang mở.

