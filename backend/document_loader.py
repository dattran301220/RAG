"""
Re-export module cho Document Loader học thuật.
Cung cấp interface thuận tiện từ thư mục gốc của backend.
"""

from app.services.document_loader import (  # noqa: F401
    RawDocument,
    DocumentChunkResult,
    clean_academic_text,
    extract_from_text,
    extract_from_docx,
    extract_from_pdf,
    extract_documents,
    format_context_header,
    AcademicSemanticSplitter,
    AcademicDocumentLoader,
    document_loader,
)

__all__ = [
    "RawDocument",
    "DocumentChunkResult",
    "clean_academic_text",
    "extract_from_text",
    "extract_from_docx",
    "extract_from_pdf",
    "extract_documents",
    "format_context_header",
    "AcademicSemanticSplitter",
    "AcademicDocumentLoader",
    "document_loader",
]

