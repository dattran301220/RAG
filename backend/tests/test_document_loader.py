import pytest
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
