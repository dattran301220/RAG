from typing import List, Optional, Dict, Any, Tuple, Iterator
from app.services.vector_store import vector_store_service, ScoredChunkResult
from app.services.llm_provider import ollama_service

DEFAULT_ACADEMIC_SYSTEM_PROMPT = """Bạn là Trợ lý Học thuật Đại học thông minh, chuẩn mực và trung thực.
Nhiệm vụ của bạn là giải đáp thắc mắc của sinh viên và giảng viên DỰA HOÀN TOÀN VÀO TÀI LIỆU HỌC THUẬT ĐƯỢC CUNG CẤP.

QUY TẮC BẮT BUỘC:
1. TRUNG THỰC & CHÍNH XÁC: Chỉ trả lời dựa trên thông tin có trong phần 'TÀI LIỆU THAM KHẢO'.
   Tuyệt đối KHÔNG suy diễn hoặc bịa đặt kiến thức ngoài tài liệu.
2. TRÍCH DẪN NGUỒN CỤ THỂ: Với mỗi ý trả lời, hãy chỉ rõ nguồn thông tin theo định dạng: [Tên tài liệu, Trang X].
3. TỪ CHỐI ẢO GIÁC: Nếu trong phần 'TÀI LIỆU THAM KHẢO' không chứa đủ thông tin để trả lời câu hỏi,
   hãy trả lời thẳng thắn: 'Xin lỗi, tài liệu giáo trình hiện tại không chứa thông tin để trả lời câu hỏi này.'
   và gợi ý sinh viên tra cứu thêm hoặc liên hệ giảng viên.
4. PHONG CÁCH KHOA HỌC: Trình bày rõ ràng, mạch lạc, dễ hiểu, dùng ngôn từ học thuật chuẩn mực."""


class RAGEngine:
    """Bộ máy Retrieval-Augmented Generation (RAG) phục vụ tra cứu học thuật."""

    def __init__(
        self,
        top_k: int = 5,
        score_threshold: float = 0.45,
        system_prompt: Optional[str] = None,
    ):
        self.top_k = top_k
        self.score_threshold = score_threshold
        self.system_prompt = system_prompt or DEFAULT_ACADEMIC_SYSTEM_PROMPT

    def build_academic_prompt(
        self,
        question: str,
        chunks: List[ScoredChunkResult],
    ) -> str:
        """Đóng gói câu hỏi và các đoạn trích dẫn thành prompt học thuật hoàn chỉnh."""
        if not chunks:
            context_section = "(Không tìm thấy đoạn trích nào có độ tương đồng phù hợp trong kho kiến thức môn học)."
        else:
            context_parts = []
            for idx, c in enumerate(chunks, 1):
                file_name = c.metadata.get("file_name", "Tài liệu học thuật")
                part = (
                    f"--- [Nguồn {idx}: {file_name} | Trang: {c.page_number} | "
                    f"Môn: {c.course_id} | Điểm tương đồng: {c.score:.2f}] ---\n"
                    f"{c.chunk_text}"
                )
                context_parts.append(part)
            context_section = "\n\n".join(context_parts)

        prompt = (
            f"=== TÀI LIỆU THAM KHẢO ===\n"
            f"{context_section}\n\n"
            f"=== CÂU HỎI CỦA SINH VIÊN ===\n"
            f"{question.strip()}\n\n"
            f"=== YÊU CẦU TRẢ LỜI ===\n"
            f"Dựa vào các tài liệu tham khảo trên, hãy trả lời câu hỏi một cách chi tiết, chính xác "
            f"và trích dẫn nguồn cụ thể [Tên tài liệu, Trang X]."
        )
        return prompt

    def retrieve_context(
        self,
        question: str,
        course_id: Optional[str] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ) -> Tuple[List[ScoredChunkResult], List[Dict[str, Any]]]:
        """Truy xuất các đoạn văn bản tương đồng từ Qdrant và đóng gói metadata trích dẫn."""
        clean_question = question.strip() if question else ""
        if not clean_question:
            return [], []

        # 1. Vector hóa câu hỏi
        query_vector = ollama_service.get_embedding(clean_question)
        if not query_vector:
            return [], []

        # 2. Tìm kiếm trong Qdrant
        k = top_k if top_k is not None else self.top_k
        threshold = score_threshold if score_threshold is not None else self.score_threshold

        chunks = vector_store_service.search_similar_chunks(
            query_vector=query_vector,
            course_id=course_id,
            top_k=k,
            score_threshold=threshold,
        )

        # 3. Đóng gói danh sách trích dẫn (citations) gửi kèm cho Frontend
        citations: List[Dict[str, Any]] = []
        for c in chunks:
            citations.append(
                {
                    "chunk_id": c.chunk_id,
                    "document_id": c.document_id,
                    "course_id": c.course_id,
                    "page_number": c.page_number,
                    "file_name": c.metadata.get("file_name", "Tài liệu học thuật"),
                    "score": round(float(c.score), 4),
                    "chunk_text": c.chunk_text,
                }
            )

        return chunks, citations

    def query_stream(
        self,
        question: str,
        course_id: Optional[str] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ) -> Tuple[List[Dict[str, Any]], Iterator[str]]:
        """Hỏi đáp sinh viên dạng Streaming phục vụ Server-Sent Events (SSE)."""
        chunks, citations = self.retrieve_context(
            question=question,
            course_id=course_id,
            top_k=top_k,
            score_threshold=score_threshold,
        )

        prompt = self.build_academic_prompt(question=question, chunks=chunks)
        token_stream = ollama_service.generate_stream(
            prompt=prompt,
            system_prompt=self.system_prompt,
        )

        return citations, token_stream

    def query(
        self,
        question: str,
        course_id: Optional[str] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Hỏi đáp sinh viên dạng đồng bộ (trả về kết quả hoàn chỉnh)."""
        chunks, citations = self.retrieve_context(
            question=question,
            course_id=course_id,
            top_k=top_k,
            score_threshold=score_threshold,
        )

        prompt = self.build_academic_prompt(question=question, chunks=chunks)
        answer = ollama_service.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
        )

        return {
            "question": question,
            "answer": answer,
            "citations": citations,
        }


# Singleton instance dùng chung toàn hệ thống
rag_engine = RAGEngine()
