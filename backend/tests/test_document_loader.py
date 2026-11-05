import io
from unittest.mock import MagicMock, patch
import docx
import pytest
from app.services.document_loader import (
    RawDocument,
    DocumentChunkResult,
    clean_academic_text,
    extract_from_text,
    extract_from_docx,
    extract_from_pdf,
    extract_documents,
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


def test_extract_text_document():
    raw_content = b"Dong 1: Gioi thieu\n\nDong 2: Noi dung"
    docs = extract_documents(raw_content, file_type="txt")
    assert len(docs) == 1
    assert docs[0].page_number == 1
    assert "Dong 1: Gioi thieu" in docs[0].content


def test_extract_docx_document():
    doc = docx.Document()
    doc.add_heading("Chuong 1: Tong quan", level=1)
    doc.add_paragraph("Noi dung ve cau truc du lieu va giai thuat.")
    buf = io.BytesIO()
    doc.save(buf)
    docx_bytes = buf.getvalue()

    docs = extract_documents(docx_bytes, file_type="docx")
    assert len(docs) == 1
    assert docs[0].page_number == 1
    assert "Chuong 1: Tong quan" in docs[0].content
    assert "Noi dung ve cau truc du lieu va giai thuat." in docs[0].content


def test_extract_pdf_document_mocked():
    page1 = MagicMock()
    page1.extract_text.return_value = "Trang 1: Dai so tuyen tinh"
    page2 = MagicMock()
    page2.extract_text.return_value = "Trang 2: Khong gian vector"
    page3_empty = MagicMock()
    page3_empty.extract_text.return_value = "   "

    mock_reader = MagicMock()
    mock_reader.pages = [page1, page2, page3_empty]

    with patch("pypdf.PdfReader", return_value=mock_reader):
        docs = extract_from_pdf(b"fake_pdf_bytes")

    assert len(docs) == 2
    assert docs[0].page_number == 1
    assert "Trang 1: Dai so tuyen tinh" in docs[0].content
    assert docs[1].page_number == 2
    assert "Trang 2: Khong gian vector" in docs[1].content


def test_extract_unsupported_type_raises_value_error():
    with pytest.raises(ValueError, match="khong duoc ho tro"):
        extract_documents(b"dummy_data", file_type="mp4")
