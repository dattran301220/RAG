import io
import os
import re
from dataclasses import dataclass, field
from typing import Dict, Any, List, Union, BinaryIO, Optional

import docx
import pypdf


@dataclass
class RawDocument:
    """Đại diện cho văn bản thô trích xuất từ 1 trang hoặc 1 phần tài liệu."""
    content: str
    page_number: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DocumentChunkResult:
    """Đoạn văn bản sau khi được cắt chunk và tiêm header ngữ cảnh."""
    chunk_index: int
    chunk_text: str
    enriched_text: str
    page_number: int
    metadata: Dict[str, Any] = field(default_factory=dict)


def clean_academic_text(text: str) -> str:
    """
    Tiền xử lý và làm sạch văn bản học thuật:
    - Chuẩn hóa ngắt dòng Windows/Unix (\r\n -> \n).
    - Chuẩn hóa khoảng trắng lặp, tab thành dấu cách đơn.
    - Xóa các ký tự điều khiển lạ.
    - Nối các dòng bị ngắt ngẫu nhiên giữa câu (unintentional line breaks trong PDF).
    - Bảo toàn ngắt đoạn kép (\n\n) và ngắt dòng sau tiêu đề kết thúc bằng ':'.
    """
    if not text:
        return ""

    # 1. Chuẩn hóa newline và xóa ký tự điều khiển
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

    # 2. Tách thành các khối đoạn văn phân cách bởi 2 hoặc nhiều dòng trống
    paragraphs = re.split(r"\n{2,}", text)
    cleaned_paragraphs = []

    for para in paragraphs:
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in para.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            continue

        # Nối các dòng trong paragraph
        para_text = ""
        for i, line in enumerate(lines):
            if i == 0:
                para_text = line
            else:
                prev_line = lines[i - 1]
                # Nếu dòng trước kết thúc bằng dấu hai chấm ':' hoặc tiêu đề/gạch đầu dòng, giữ lại \n
                if prev_line.endswith(":") or prev_line.startswith(("-", "*", "#")) or line.startswith(("-", "*", "#")):
                    para_text += "\n" + line
                else:
                    para_text += " " + line

        cleaned_paragraphs.append(para_text)

    result = "\n\n".join(cleaned_paragraphs)
    return result.strip()


def _to_bytes_stream(file_input: Union[str, bytes, BinaryIO]) -> io.BytesIO:
    """Chuyển đổi input (đường dẫn, mảng bytes hoặc stream) thành io.BytesIO."""
    if isinstance(file_input, str):
        if not os.path.exists(file_input):
            raise FileNotFoundError(f"Khong tim thay tep: {file_input}")
        with open(file_input, "rb") as f:
            return io.BytesIO(f.read())
    elif isinstance(file_input, bytes):
        return io.BytesIO(file_input)
    elif hasattr(file_input, "read"):
        data = file_input.read()
        return io.BytesIO(data if isinstance(data, bytes) else data.encode("utf-8"))
    else:
        raise TypeError("file_input phai la str (duong dan), bytes hoac file-like stream")


def extract_from_text(file_input: Union[str, bytes, BinaryIO]) -> List[RawDocument]:
    """Trích xuất văn bản từ file TXT hoặc Markdown."""
    stream = _to_bytes_stream(file_input)
    raw_bytes = stream.getvalue()
    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content = raw_bytes.decode("latin-1", errors="ignore")

    cleaned = clean_academic_text(content)
    if not cleaned:
        return []
    return [RawDocument(content=cleaned, page_number=1, metadata={"format": "txt"})]


def extract_from_docx(file_input: Union[str, bytes, BinaryIO]) -> List[RawDocument]:
    """Trích xuất văn bản từ tài liệu Word (.docx)."""
    stream = _to_bytes_stream(file_input)
    doc = docx.Document(stream)

    text_parts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            if para.style.name.startswith("Heading"):
                text_parts.append(f"\n\n## {text}\n")
            else:
                text_parts.append(text)

    full_text = "\n".join(text_parts)
    cleaned = clean_academic_text(full_text)
    if not cleaned:
        return []
    return [RawDocument(content=cleaned, page_number=1, metadata={"format": "docx"})]


def extract_from_pdf(file_input: Union[str, bytes, BinaryIO]) -> List[RawDocument]:
    """
    Trích xuất văn bản theo từng trang từ file PDF.
    Bảo toàn số trang page_number và loại bỏ các trang rỗng.
    """
    stream = _to_bytes_stream(file_input)
    reader = pypdf.PdfReader(stream)

    documents = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as e:
            print(f"[PDF Warning] Khong the trich xuat trang {idx}: {e}")
            page_text = ""

        cleaned = clean_academic_text(page_text)
        if cleaned:
            documents.append(
                RawDocument(
                    content=cleaned,
                    page_number=idx,
                    metadata={"format": "pdf", "page": idx},
                )
            )

    return documents


def extract_documents(
    file_input: Union[str, bytes, BinaryIO],
    file_type: str,
) -> List[RawDocument]:
    """
    Hàm Dispatcher trích xuất tài liệu dựa trên định dạng file (pdf, docx, txt, md).
    """
    normalized_type = file_type.lower().strip().lstrip(".")
    if normalized_type == "pdf":
        return extract_from_pdf(file_input)
    elif normalized_type in ("docx", "doc"):
        return extract_from_docx(file_input)
    elif normalized_type in ("txt", "md", "markdown"):
        return extract_from_text(file_input)
    else:
        raise ValueError(f"Dinh dang file '{file_type}' khong duoc ho tro")


def format_context_header(
    document_title: str = "",
    course_code: str = "",
    course_name: str = "",
    page_number: int = 1,
) -> str:
    """
    Tạo header ngữ cảnh chuẩn học thuật tiêm vào đầu mỗi chunk:
    Ví dụ: [Tai lieu: Giao trinh DSA | Mon hoc: CS101 - Cau truc du lieu | Trang: 12]
    """
    parts = []
    if document_title:
        parts.append(f"Tai lieu: {document_title}")
    if course_code or course_name:
        course_str = f"{course_code} - {course_name}".strip(" -")
        parts.append(f"Mon hoc: {course_str}")
    if page_number:
        parts.append(f"Trang: {page_number}")

    header_body = " | ".join(parts)
    return f"[{header_body}]"


class AcademicSemanticSplitter:
    """
    Bộ cắt văn bản đệ quy có nhận thức ranh giới câu và đoạn văn.
    Bảo toàn cấu trúc học thuật, ngắt tại dấu chấm câu và tiêm Context Header.
    """

    def __init__(
        self,
        chunk_size: int = 600,
        chunk_overlap: int = 120,
        separators: Optional[List[str]] = None,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = separators or ["\n\n", "\n", ". ", "? ", "! ", "; ", " "]

    def _split_text(self, text: str) -> List[str]:
        """Tách văn bản theo kích thước và ranh giới separators."""
        text = text.strip()
        if not text:
            return []
        if len(text) <= self.chunk_size:
            return [text]

        # Tìm separator xuất hiện trong text
        chosen_sep = None
        for sep in self.separators:
            if sep in text:
                chosen_sep = sep
                break

        if not chosen_sep:
            # Fallback cắt thô nếu không còn separator nào
            chunks = []
            start = 0
            while start < len(text):
                end = min(start + self.chunk_size, len(text))
                chunks.append(text[start:end].strip())
                if end == len(text):
                    break
                start += max(1, self.chunk_size - self.chunk_overlap)
            return [c for c in chunks if c]

        splits = text.split(chosen_sep)
        chunks = []
        current_chunk = []
        current_len = 0

        for piece in splits:
            if not piece:
                continue
            piece_str = piece + chosen_sep
            piece_len = len(piece_str)

            if current_len + piece_len > self.chunk_size and current_chunk:
                combined = "".join(current_chunk).strip()
                if combined:
                    chunks.append(combined)

                # Giữ lại overlap
                overlap_chunk = []
                overlap_len = 0
                for item in reversed(current_chunk):
                    if overlap_len + len(item) <= self.chunk_overlap:
                        overlap_chunk.insert(0, item)
                        overlap_len += len(item)
                    else:
                        break
                current_chunk = overlap_chunk
                current_len = overlap_len

            current_chunk.append(piece_str)
            current_len += piece_len

        if current_chunk:
            combined = "".join(current_chunk).strip()
            if combined:
                chunks.append(combined)

        return chunks

    def split_raw_documents(
        self,
        raw_docs: List[RawDocument],
        course_code: str = "",
        course_name: str = "",
        document_title: str = "",
    ) -> List[DocumentChunkResult]:
        """
        Cắt danh sách RawDocument thành DocumentChunkResult kèm Header ngữ cảnh.
        """
        results = []
        global_chunk_idx = 0

        for doc in raw_docs:
            raw_text = doc.content.strip()
            if not raw_text:
                continue

            text_chunks = self._split_text(raw_text)
            for chunk_str in text_chunks:
                header = format_context_header(
                    document_title=document_title,
                    course_code=course_code,
                    course_name=course_name,
                    page_number=doc.page_number,
                )
                enriched = f"{header}\n---\n{chunk_str}"

                results.append(
                    DocumentChunkResult(
                        chunk_index=global_chunk_idx,
                        chunk_text=chunk_str,
                        enriched_text=enriched,
                        page_number=doc.page_number,
                        metadata={
                            "document_title": document_title,
                            "course_code": course_code,
                            "course_name": course_name,
                            **doc.metadata,
                        },
                    )
                )
                global_chunk_idx += 1

        return results


class AcademicDocumentLoader:
    """
    Facade xử lý toàn diện quy trình nạp tài liệu học thuật:
    Nhận file (path/bytes) -> Trích xuất trang (PDF/DOCX/TXT) -> Cắt chunk semantic -> Tiêm header ngữ cảnh.
    """

    def __init__(
        self,
        chunk_size: int = 600,
        chunk_overlap: int = 120,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.splitter = AcademicSemanticSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def process_file(
        self,
        file_input: Union[str, bytes, BinaryIO],
        file_name: str,
        file_type: str,
        course_code: str = "",
        course_name: str = "",
    ) -> List[DocumentChunkResult]:
        """
        Nạp file, phân tách nội dung theo trang và cắt thành danh sách chunks chuẩn hóa.
        """
        # 1. Trích xuất trang bảo toàn page_number
        raw_documents = extract_documents(file_input=file_input, file_type=file_type)
        if not raw_documents:
            return []

        # 2. Cắt chunk và tiêm ngữ cảnh
        chunks = self.splitter.split_raw_documents(
            raw_docs=raw_documents,
            course_code=course_code,
            course_name=course_name,
            document_title=file_name,
        )
        return chunks


# Singleton instance
document_loader = AcademicDocumentLoader()
