"""Dựng prompt tư vấn học tập cá nhân hoá và sinh lời khuyên của `MultiAIProvider`.

Tách từ `dss/core/models.py`; đường import cũ `from dss.core.models import ...` vẫn dùng được.
"""

from __future__ import annotations

from datetime import datetime

from dss.security.prompt_boundary import AI_SYSTEM_POLICY, render_retrieved_context, sanitize_student_text


class AdviceMixin:
    """Phần dựng prompt và sinh lời khuyên của `MultiAIProvider` (dss/core/models.py)."""

    def _estimate_study_weeks(self, predicted_gpa, weakness_count):
        """Thời lượng kế hoạch cố định 4 tuần — đủ ngắn để cụ thể, hành động được ngay,
        thay vì kéo dài 6-8 tuần khiến kế hoạch dễ bị chung chung ở các tuần cuối."""
        return 4

    def _prepare_personalized_advice_prompt(
        self, student_weaknesses, predicted_gpa, relevant_docs, student_profile=None
    ):
        """Trả về prompt + metadata dùng cho cả stream và fallback.

        Bảo mật (Phase 8A): `risk_level`/`progress_note`/từng điểm yếu được
        làm sạch qua `sanitize_student_text` (che định danh, giới hạn độ
        dài) trước khi vào prompt. Tài liệu RAG (`relevant_docs`, nội dung
        có thể đến từ dữ liệu người dùng tải lên / pgvector) được coi là DỮ
        LIỆU KHÔNG ĐÁNG TIN — đưa vào prompt qua `render_retrieved_context`
        (bọc rõ ràng, loại câu lệnh giống prompt-injection) thay vì nối
        chuỗi trực tiếp. `relevant_docs_str` (hiển thị UI fallback cho
        người dùng) vẫn giữ định dạng gạch đầu dòng dễ đọc, tách biệt khỏi
        khối văn bản KHÔNG ĐÁNG TIN thực sự gửi cho AI provider."""
        profile = student_profile or {}
        # K-3: nhãn nguồn số liệu (mô hình Production hay điểm quan sát được) do
        # ai_advisor.py truyền vào qua predict_for_student() — KHÔNG mặc định
        # gọi đây là "dự đoán" khi không chắc số liệu có qua mô hình hay không.
        gpa_label = sanitize_student_text(profile.get("gpa_label", "Điểm dự đoán (GPA)"), max_chars=100)
        risk_level = sanitize_student_text(profile.get("risk_level", "trung bình"), max_chars=100)
        progress_note = sanitize_student_text(
            profile.get("progress_note", "chưa có dữ liệu tiến bộ rõ ràng"), max_chars=300
        )
        plan_weeks = int(
            profile.get("plan_weeks") or self._estimate_study_weeks(predicted_gpa, len(student_weaknesses or []))
        )

        weaknesses_str = (
            "\n".join([f"- {sanitize_student_text(w, max_chars=200)}" for w in (student_weaknesses or [])[:10]])
            if student_weaknesses
            else "- Không có điểm yếu đặc biệt"
        )
        relevant_docs_str = (
            "\n".join(
                [
                    f"- **{sanitize_student_text(doc.get('title', ''), max_chars=150)}**: "
                    f"{sanitize_student_text(doc.get('content', ''), max_chars=500)}..."
                    for doc in relevant_docs[:5]
                ]
            )
            if relevant_docs
            else "- Không có tài liệu gợi ý"
        )
        low_confidence_note = ""
        if relevant_docs and any(doc.get("low_confidence") for doc in relevant_docs):
            # Điểm tương đồng RAG thấp ngay cả với tài liệu đứng đầu (xem
            # RAG_LOW_CONFIDENCE_FLOOR ở dss/config.py) — không chắc các tài liệu
            # trên thực sự khớp chủ đề, nhắc LLM không trích dẫn như chắc chắn.
            low_confidence_note = (
                "\n\n(Lưu ý: độ liên quan giữa các tài liệu trên với điểm yếu đang tư vấn không cao — "
                "hãy dùng như tham khảo mở rộng, không khẳng định chắc chắn khớp chủ đề.)"
            )
            relevant_docs_str += low_confidence_note
        context_block = render_retrieved_context(relevant_docs or []) + low_confidence_note
        prompt = f"""{AI_SYSTEM_POLICY}

Bạn là một cố vấn học tập gần gũi, tinh tế và thực tế. Mục tiêu là giúp sinh viên thấy rõ hướng đi tiếp theo, theo giọng văn tự nhiên như một người thầy/cố vấn giàu kinh nghiệm.

## THÔNG TIN SINH VIÊN:
- {gpa_label}: {predicted_gpa:.2f}
- Mức độ rủi ro học tập: {risk_level}
- Mức độ tiến bộ gần đây: {progress_note}
- Điểm yếu được phát hiện:
{weaknesses_str}

## TÀI LIỆU GỢI Ý (RAG):
{context_block}

## YÊU CẦU:
Viết một báo cáo phân tích và kế hoạch học tập CHI TIẾT trong {plan_weeks} tuần, gồm các phần:
1. Tóm tắt tình trạng học tập — nêu rõ nguyên nhân khả dĩ đằng sau từng điểm yếu, không chỉ liệt kê lại số liệu.
2. Cảnh báo rủi ro — giải thích vì sao mức độ rủi ro này đáng lo (hoặc không), hậu quả cụ thể nếu không cải thiện.
3. Kế hoạch học tập theo từng tuần (liệt kê rõ Tuần 1...Tuần {plan_weeks}) — mỗi tuần cần có: mục tiêu cụ thể, 2-3 hoạt động/bài tập THỰC TẾ (không chỉ nói chung chung "ôn tập"), và tiêu chí biết đã hoàn thành tuần đó.
4. Đề xuất môn ưu tiên — giải thích lý do ưu tiên môn này trước, kèm ví dụ dạng bài/chủ đề cụ thể cần tập trung.
5. Gợi ý tài liệu cụ thể bám theo điểm yếu — trích dẫn rõ nội dung nào trong TÀI LIỆU GỢI Ý ở trên áp dụng cho điểm yếu nào, và cách áp dụng.
6. KPI theo dõi tiến độ mỗi tuần (ví dụ số giờ học, số bài tập, mini test) — đưa con số cụ thể, không nói chung chung.

Viết tiếng Việt mạch lạc, ấm áp, không dùng giọng mệnh lệnh kiểu "phải/lập tức", hạn chế văn phong máy móc. Ưu tiên tính cụ thể/hành động được ngay hơn là câu chữ hoa mỹ — mỗi gợi ý nên có ví dụ hoặc con số đi kèm."""
        return (
            prompt,
            weaknesses_str,
            relevant_docs_str,
            {
                "plan_weeks": plan_weeks,
                "risk_level": risk_level,
                "progress_note": progress_note,
            },
        )

    def generate_personalized_advice(
        self,
        student_weaknesses,
        predicted_gpa,
        provider="huggingface",
        use_rag=True,
        embedding_model_name="sentence-transformers/all-MiniLM-L6-v2",
        use_warehouse_data=True,
        student_profile=None,
        runtime_documents=None,
        role="Sinh viên",
        prefetched_relevant_docs=None,
        **kwargs,
    ):
        """
        Tạo lời khuyên học tập cá nhân hóa sử dụng RAG và AI provider (Streaming).

        `use_warehouse_data`/`runtime_documents`: GIỮ trong chữ ký để không phá
        các nơi gọi hiện có (ai_advisor.py, llm_service.py truyền cả hai theo
        tên), nhưng KHÔNG còn dùng để chọn tài liệu trích dẫn — theo thiết kế
        NHÓM F, bối cảnh runtime (dataset/hồ sơ sinh viên) không được coi là
        nguồn trích dẫn (xem REPORT.md Mục 8.2 điểm 4). Trên thực tế
        `runtime_documents` do ai_advisor.py truyền vào LUÔN là `[]` (xem
        comment tại nơi gọi: "TUYỆT ĐỐI không chèn hồ sơ sinh viên vào vector
        documents/RAG"), nên không có hành vi nào bị mất khi bỏ dùng ở đây.

        NHÓM F remediation pass (đợt 2, đọc lập review 2026-09): trước đây hàm
        này tự gọi `self.find_relevant_documents_rag` — đường RAG CŨ đọc thẳng
        19 tài liệu viết cứng trong `_init_enhanced_knowledge_base`, hoàn toàn
        KHÔNG qua lọc quản trị (`document_governance.is_document_usable`) khi
        không chạy REAL_LMS mode. Đây chính là đường sinh ra NỘI DUNG THẬT của
        "Kế hoạch học tập" (nút chính, mọi provider) VÀ của "So sánh AI"
        (`_run_compare_ai` -> `llm_service.compare_providers` ->
        `_run_one_provider` -> hàm này) — rộng hơn nhiều so với closure
        `_find_docs_rag_safe` trong ai_advisor.py (closure đó chỉ phục vụ
        khung "Bằng chứng & Nguồn tham khảo"/xem trước, KHÔNG phải nguồn tài
        liệu thật sự được đưa vào prompt). Sửa: gọi `rag_service.retrieve_unified_context`
        — CÙNG một hàm mà `_find_docs_rag_safe` dùng — để nội dung kế hoạch
        thật sự sinh ra và khung "Bằng chứng & Nguồn tham khảo"/`verify_citations`
        luôn xét TRÊN CÙNG một tập tài liệu đã qua duyệt (trước đây có thể lệch
        nhau: plan trích tài liệu A, panel bằng chứng lại kiểm tra tài liệu B).

        H-2 (đọc lập review kiến trúc thương mại, đợt 3): dù đã hợp nhất về
        CÙNG MỘT HÀM truy xuất (`retrieve_unified_context`), gọi hàm đó HAI
        LẦN cho CÙNG một response (1 lần ở đây để build prompt, 1 lần nữa ở
        `ai_advisor.py` sau khi stream xong để build khung "Bằng chứng &
        Nguồn tham khảo"/`verify_citations`) vẫn có rủi ro lý thuyết trả về
        HAI TẬP TÀI LIỆU KHÁC NHAU nếu trạng thái duyệt/kho tri thức thay đổi
        giữa 2 lần gọi (vd. Admin duyệt/từ chối 1 tài liệu ngay trong lúc
        streaming). `prefetched_relevant_docs`: nếu nơi gọi ĐÃ tự truy xuất
        trước (khuyến khích — xem `ai_advisor.py`), truyền list đó vào đây để
        dùng LẠI Y NGUYÊN thay vì truy xuất lần nữa — đảm bảo prompt gửi LLM
        và tài liệu hiển thị/kiểm tra trích dẫn LUÔN là CÙNG MỘT TẬP object,
        không phải 2 lần gọi độc lập có thể lệch nhau. Nếu không truyền
        (vd. đường `_run_compare_ai`/`compare_providers`, chưa refactor để
        pre-fetch), hàm tự truy xuất như cũ.
        """
        relevant_docs = []
        rag_query = ""
        if prefetched_relevant_docs is not None:
            relevant_docs = prefetched_relevant_docs
        elif use_rag and student_weaknesses:
            rag_query = self._build_rag_query_from_weaknesses(student_weaknesses, student_profile=student_profile)
            hf_token = kwargs.get("hf_token", self.get_api_key_from_secrets("huggingface"))
            from dss.services import rag_service as _rag_service

            _unified = _rag_service.retrieve_unified_context(
                self,
                rag_query,
                role=role,
                namespace=_rag_service.NAMESPACE_STUDENT_LEARNING,
                top_k=5,
                embedding_model_name=embedding_model_name,
                hf_token=hf_token,
            )
            relevant_docs = _unified.get("chunks", [])

        prompt, weaknesses_str, relevant_docs_str, advice_meta = self._prepare_personalized_advice_prompt(
            student_weaknesses, predicted_gpa, relevant_docs, student_profile=student_profile
        )

        response_stream = self.call_ai_provider(prompt, provider=provider, **kwargs)

        has_error = False
        first_chunk = True
        generated_chunks = []

        err_markers = ("Lỗi", "Provider không khả dụng")
        for chunk in response_stream:
            if first_chunk and chunk and str(chunk).startswith(err_markers):
                has_error = True
                fallback_chunk = (
                    f"**[CHẾ ĐỘ GIẢ LẬP AI - DO {provider.upper()} API CHƯA ĐƯỢC CẤU HÌNH HOẶC LỖI]**\n\n*{chunk}*\n\n"
                )
                generated_chunks.append(fallback_chunk)
                yield fallback_chunk
                break
            first_chunk = False
            generated_chunks.append(str(chunk))
            yield chunk

        # Một số provider (đặc biệt Gemini) có thể dừng stream giữa chừng mà KHÔNG ném lỗi
        # và KHÔNG có tín hiệu rõ ràng nào bắt được ở tầng call_ai_provider (vd. bị chặn an
        # toàn nhưng candidate vẫn báo finish_reason STOP, hoặc kết nối bị ngắt êm) — khiến
        # báo cáo trông như "đã xong" trong khi thực ra thiếu hẳn phần thân (kế hoạch tuần,
        # KPI...). Dò bằng heuristic: nội dung quá ngắn so với yêu cầu (báo cáo nhiều tuần)
        # hoặc không kết thúc bằng dấu câu hoàn chỉnh — nếu nghi ngờ, báo rõ cho người dùng
        # thay vì để họ tưởng nhầm là bản đầy đủ.
        if not has_error:
            full_text = "".join(generated_chunks).strip()
            looks_truncated = full_text and (
                len(full_text) < 800 or not full_text.endswith((".", "!", "?", '"', "”", ")", "*", ":", "-"))
            )
            if looks_truncated:
                warning_chunk = (
                    "\n\n⚠️ *Nội dung phía trên có vẻ ngắn hoặc dừng giữa chừng so với yêu "
                    "cầu (một kế hoạch nhiều tuần đầy đủ) — nhiều khả năng AI đã bị dừng sớm "
                    "(giới hạn phía nhà cung cấp, mạng chập chờn...). Hãy thử tạo lại hoặc "
                    "đổi sang provider khác nếu thấy nội dung thiếu.*"
                )
                generated_chunks.append(warning_chunk)
                yield warning_chunk

        if has_error:
            yield "Chào bạn, tôi là trợ lý ảo hỗ trợ học tập. Vì kết nối tới mô hình AI hiện đang gặp gián đoạn, tôi gửi bạn một số phân tích nhanh dựa trên hệ thống RAG:\n\n"
            yield "**1. Tóm tắt tình trạng:**\n"
            yield f"- GPA dự đoán hiện tại của bạn: **{predicted_gpa:.2f}**\n"
            yield f"- Bạn cần cải thiện các môn sau:\n{weaknesses_str}\n\n"
            yield f"**2. Tài liệu học tập được RAG đề xuất:**\n{relevant_docs_str}\n\n"
            yield "**3. Lời khuyên chung:**\n- Dành thêm thời gian ôn tập lại kiến thức nền tảng.\n- Tham khảo tài liệu gợi ý bên trên."
            generated_chunks.extend(
                [
                    "Chào bạn, tôi là trợ lý ảo hỗ trợ học tập. Vì kết nối tới mô hình AI hiện đang gặp gián đoạn, tôi gửi bạn một số phân tích nhanh dựa trên hệ thống RAG:\n\n",
                    f"**1. Tóm tắt tình trạng:**\n- GPA dự đoán hiện tại của bạn: **{predicted_gpa:.2f}**\n- Bạn cần cải thiện các môn sau:\n{weaknesses_str}\n\n",
                    f"**2. Tài liệu học tập được RAG đề xuất:**\n{relevant_docs_str}\n\n",
                    "**3. Lời khuyên chung:**\n- Dành thêm thời gian ôn tập lại kiến thức nền tảng.\n- Tham khảo tài liệu gợi ý bên trên.",
                ]
            )

        if self.data_warehouse is not None:
            try:
                self.data_warehouse.save_ai_consultation(
                    {
                        "student_id": (student_profile or {}).get("student_id", "unknown"),
                        "predicted_gpa": float(predicted_gpa),
                        "weaknesses": student_weaknesses or [],
                        "provider": provider,
                        "model_name": kwargs.get("model_name", ""),
                        "embedding_model": embedding_model_name,
                        "rag_query": rag_query,
                        "top_documents": [doc.get("title", "") for doc in relevant_docs[:5]],
                        "generated_plan": "".join(generated_chunks),
                        "metadata": advice_meta,
                        "created_at": datetime.now().isoformat(),
                    }
                )
            except Exception:
                pass
        return
