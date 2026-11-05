import re
from dataclasses import dataclass, field
from typing import Dict, Any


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
