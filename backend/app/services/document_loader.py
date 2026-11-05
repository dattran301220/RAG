import io
import os
import re
from dataclasses import dataclass, field
from typing import Dict, Any, List, Union, BinaryIO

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
        lines = [l for l in lines if l]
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
