"""Embedding và tìm tài liệu liên quan (RAG) của `MultiAIProvider`.

Tách từ `dss/core/models.py`; đường import cũ `from dss.core.models import ...` vẫn dùng được.
"""

from __future__ import annotations

import os

import streamlit as st
from sklearn.metrics.pairwise import cosine_similarity

import dss.config as dss_config
from dss.core.observability import observed


class RetrievalMixin:
    """Phần embedding + tìm tài liệu của `MultiAIProvider` (dss/core/models.py)."""

    @st.cache_resource  # Cache resource để không phải tải lại model mỗi lần
    def load_embedding_model(_self, model_name="sentence-transformers/all-MiniLM-L6-v2", hf_token=None):
        """
        Tải mô hình embedding để tìm tài liệu phù hợp (RAG).

        Parameters:
        -----------
        model_name : str
            Tên mô hình embedding (ví dụ: "sentence-transformers/all-MiniLM-L6-v2")
        hf_token : str, optional
            Hugging Face token để tải các model private

        Returns:
        --------
        tuple : (model, error)
            - model: Mô hình embedding (dss_config.SentenceTransformer hoặc tuple (tokenizer, model))
            - error: Thông báo lỗi nếu có, None nếu thành công

        Quy trình:
        1. Kiểm tra thư viện có sẵn không
        2. Ưu tiên dùng sentence-transformers (nhanh và dễ dùng hơn)
        3. Fallback: Dùng transformers trực tiếp nếu sentence-transformers không có
        """
        dss_config._ensure_local_llm_libs()
        from dss.core.release import resolve_embedding_model

        model_name = resolve_embedding_model(model_name)
        # Kiểm tra xem có thư viện cần thiết không
        if not dss_config.SENTENCE_TRANSFORMERS_AVAILABLE and not dss_config.HF_AVAILABLE:
            return None, "Chưa cài đặt sentence-transformers hoặc transformers."

        try:
            # Ưu tiên 1: Dùng sentence-transformers (nhanh và dễ dùng hơn)
            if dss_config.SENTENCE_TRANSFORMERS_AVAILABLE and dss_config.SentenceTransformer is not None:
                model = dss_config.SentenceTransformer(model_name, token=hf_token)  # Tải mô hình với token nếu cần
                return model, None  # Trả về model và None (không có lỗi)

            # Ưu tiên 2: Dùng transformers trực tiếp (fallback)
            if dss_config.HF_AVAILABLE and dss_config.AutoTokenizer is not None and dss_config.AutoModel is not None:
                tokenizer = dss_config.AutoTokenizer.from_pretrained(model_name, token=hf_token)  # Tải tokenizer
                model = dss_config.AutoModel.from_pretrained(model_name, token=hf_token)  # Tải model
                return (tokenizer, model), None  # Trả về tuple (tokenizer, model) và None

            # Nếu không có thư viện nào
            return None, "Thư viện cần thiết chưa được cài đặt"
        except Exception as e:
            # Bắt lỗi và trả về thông báo lỗi
            return None, str(e)

    @observed("rag.embedding")
    def get_embedding(self, text, embedding_model_name="sentence-transformers/all-MiniLM-L6-v2", hf_token=None):
        """
        Tạo vector embedding cho văn bản.

        Parameters:
        -----------
        text : str
            Văn bản cần chuyển thành vector embedding
        embedding_model_name : str
            Tên mô hình embedding để sử dụng
        hf_token : str, optional
            Hugging Face token nếu cần

        Returns:
        --------
        numpy.ndarray hoặc None
            Vector embedding của văn bản, None nếu có lỗi

        Quy trình:
        1. Kiểm tra xem model đã được load chưa (cache để tăng tốc)
        2. Nếu chưa hoặc khác model, tải model mới
        3. Xử lý tùy theo loại model (sentence-transformers hoặc transformers)
        4. Trả về vector embedding dạng numpy array
        """
        if not isinstance(text, str) or not text or len(text) > 12000:
            return None
        from dss.core.release import resolve_embedding_model

        embedding_model_name = resolve_embedding_model(embedding_model_name)
        try:
            # Kiểm tra xem model đã được load với đúng tên chưa (cache để tăng tốc)
            if self.embedding_model is None or self._current_embedding_model != embedding_model_name:
                # Nếu chưa load hoặc model khác, tải model mới
                self.embedding_model, err = self.load_embedding_model(embedding_model_name, hf_token)
                if err:  # Nếu có lỗi khi tải model
                    return None  # Trả về None
                self._current_embedding_model = embedding_model_name  # Lưu tên model hiện tại

            # Xử lý tùy theo loại model được tải
            if isinstance(self.embedding_model, tuple):
                if not dss_config.TORCH_AVAILABLE:
                    return None
                tokenizer, model = self.embedding_model
                inputs = tokenizer(text, return_tensors="pt", padding=True, truncation=True, max_length=512)
                if dss_config.TORCH_AVAILABLE:
                    inputs = {k: v.to(model.device) for k, v in inputs.items()}
                with dss_config.torch.no_grad():
                    outputs = model(**inputs)
                embedding = outputs.last_hidden_state.mean(dim=1).squeeze()
            else:
                # Trường hợp 2: Model là dss_config.SentenceTransformer (dễ dùng hơn)
                embedding = self.embedding_model.encode(text, convert_to_tensor=True)  # Encode text thành vector

            # Chuyển embedding về numpy array (từ tensor nếu cần)
            return embedding.cpu().numpy() if hasattr(embedding, 'cpu') else embedding
        except Exception:
            # Nếu có lỗi, trả về None
            return None

    def find_relevant_documents_rag(
        self,
        query_text,
        top_k=dss_config.RAG_TOP_K_DEFAULT,
        embedding_model_name="sentence-transformers/all-MiniLM-L6-v2",
        hf_token=None,
        use_warehouse_data=True,
        runtime_documents=None,
        role="Sinh viên",
        namespace="student_learning",
        mode=None,
    ):
        """
        Tìm tài liệu phù hợp nhất sử dụng RAG (Retrieval-Augmented Generation).
        Sử dụng embedding để tìm các tài liệu có độ tương đồng cao nhất với điểm yếu của sinh viên.
        TÍCH HỢP: Sử dụng dữ liệu từ kho (warehouse) để học từ lịch sử.

        Parameters:
        -----------
        query_text : str
            Câu truy vấn (ví dụ: "cách cải thiện điểm toán")
        top_k : int
            Số lượng tài liệu phù hợp nhất cần trả về
        embedding_model_name : str
            Tên mô hình embedding để sử dụng
        hf_token : str, optional
            Hugging Face token nếu cần
        use_warehouse_data : bool
            Có sử dụng dữ liệu từ kho để học không

        Returns:
        --------
        list : Danh sách các tài liệu phù hợp nhất (top_k documents)

        Quy trình RAG nâng cấp:
        1. Tạo embedding cho câu truy vấn
        2. Lấy tài liệu từ knowledge base + dữ liệu từ kho (nếu bật)
        3. Sử dụng VectorStore để cache embeddings (tăng tốc)
        4. Tính cosine similarity giữa query và mỗi document
        5. Sắp xếp theo độ tương đồng giảm dần
        6. Trả về top_k tài liệu phù hợp nhất
        # Bước 1: Thu thập toàn bộ tài liệu từ knowledge base và kho dữ liệu
        """
        if not isinstance(query_text, str) or len(query_text) > 2000 or top_k < 1 or top_k > 20:
            return []
        active_mode = mode or os.environ.get("EDUDSS_MODE", "DEMO_SYNTHETIC")
        from dss.core.runtime_mode import is_production as _is_production

        all_documents = []

        # 1a. Thêm tài liệu từ knowledge base
        for doc in self.knowledge_base["documents"]:
            # MỤC 11 & 12: Trong REAL_LMS mode, chỉ tài liệu APPROVED và có source_verified mới được truy xuất
            if active_mode == "REAL_LMS" or _is_production():
                if doc.get("status") != "APPROVED" or not doc.get("source_verified"):
                    continue

            all_documents.append(
                {
                    'id': doc['id'],
                    'title': doc['title'],
                    'content': doc['content'],
                    'tags': doc.get('tags', []),
                    'source': 'knowledge_base',
                    'reference': doc.get('reference', ''),
                    'status': doc.get('status', 'DRAFT'),
                    'source_verified': doc.get('source_verified', False),
                    'permission_scope': doc.get('permission_scope', 'student_learning'),
                    'text': f"{doc['title']} {doc['content']} {' '.join(doc.get('tags', []))}",
                }
            )

        # 1b. Thêm tài liệu runtime từ dataset đang upload (nếu có)
        for i, doc in enumerate((runtime_documents or [])[:20]):
            title = str(doc.get("title", f"Ngữ cảnh dataset #{i + 1}"))
            content = str(doc.get("content", ""))[:4000].strip()
            if not content:
                continue
            tags = doc.get("tags", [])
            if not isinstance(tags, list):
                tags = [str(tags)]
            all_documents.append(
                {
                    "id": str(doc.get("id", f"runtime_{i}")),
                    "title": title,
                    "content": content,
                    "tags": tags,
                    "source": doc.get("source", "uploaded_dataset"),
                    "text": f"{title} {content} {' '.join(tags)}",
                }
            )

        # Bước 2: Tạo embedding cho câu truy vấn
        query_embedding = self.get_embedding(query_text, embedding_model_name, hf_token)

        # 2b. Thêm dữ liệu từ kho (warehouse) nếu bật VÀ thuộc namespace admin_operations
        # MỤC 13: Cố vấn học tập sinh viên tuyệt đối KHÔNG trộn lịch sử đánh giá mô hình / huấn luyện vào tài liệu học tập
        if use_warehouse_data and self.data_warehouse and namespace == "admin_operations" and role == "Admin":
            # Lấy dữ liệu đánh giá để học từ kết quả
            evaluations = self.data_warehouse.get_evaluation_data_for_rag(limit=10)
            for eval_data in evaluations:
                model_name = eval_data.get('model_name', 'Unknown')
                metrics = eval_data.get('evaluation_results', {})

                # Tạo document từ dữ liệu đánh giá
                content = f"Mô hình {model_name} đã được huấn luyện với kết quả: "
                if isinstance(metrics, dict):
                    metric_str = ", ".join(
                        [
                            f"{k}: {v:.4f}" if isinstance(v, (int, float)) else f"{k}: {v}"
                            for k, v in list(metrics.items())[:5]
                        ]
                    )
                    content += metric_str

                all_documents.append(
                    {
                        'id': f"eval_{eval_data.get('evaluation_id', '')}",
                        'title': f"Kết quả đánh giá mô hình {model_name}",
                        'content': content,
                        'tags': ['đánh giá', 'mô hình', model_name.lower()],
                        'source': 'warehouse_evaluation',
                        'text': f"Kết quả đánh giá mô hình {model_name} {content}",
                    }
                )

            # Lấy lịch sử huấn luyện
            training_history = self.data_warehouse.get_training_history_for_rag(limit=5)
            for train_data in training_history:
                model_name = train_data.get('model_name', 'Unknown')
                metrics = train_data.get('metrics', {})

                content = f"Mô hình {model_name} đã được huấn luyện. "
                if isinstance(metrics, dict):
                    metric_str = ", ".join(
                        [
                            f"{k}: {v:.4f}" if isinstance(v, (int, float)) else f"{k}: {v}"
                            for k, v in list(metrics.items())[:3]
                        ]
                    )
                    content += f"Metrics: {metric_str}"

                all_documents.append(
                    {
                        'id': f"train_{train_data.get('training_id', '')}",
                        'title': f"Lịch sử huấn luyện {model_name}",
                        'content': content,
                        'tags': ['huấn luyện', 'lịch sử', model_name.lower()],
                        'source': 'warehouse_training',
                        'text': f"Lịch sử huấn luyện {model_name} {content}",
                    }
                )

        # Bước 3: Tính toán điểm tương đồng
        similarities = []

        if query_embedding is not None:
            # 3a. Dùng Embeddings
            for doc in all_documents:
                doc_id = doc['id']
                doc_text = doc['text']
                # Tài liệu runtime (hồ sơ sinh viên đang tư vấn, dữ liệu upload) có ID cố
                # định theo student_id nhưng NỘI DUNG thay đổi mỗi lần tính lại — không được
                # dùng cache trên đĩa (vĩnh viễn theo doc_id) cho loại này, nếu không lần tư
                # vấn sau sẽ so khớp bằng embedding cũ dù nội dung đã khác.
                is_persistent_doc = doc.get('source') in (
                    'knowledge_base',
                    'warehouse_evaluation',
                    'warehouse_training',
                )
                doc_embedding = (
                    self.vector_store.load_embedding(doc_id, embedding_model_name) if is_persistent_doc else None
                )

                if doc_embedding is None:
                    # Nếu chưa có trong cache, tạo embedding mới
                    doc_embedding = self.get_embedding(doc_text, embedding_model_name, hf_token)
                    if doc_embedding is not None and is_persistent_doc:
                        # Lưu vào cache để lần sau không phải tính lại (chỉ áp dụng cho
                        # tài liệu có nội dung ổn định lâu dài)
                        self.vector_store.save_embedding(doc_id, doc_embedding, embedding_model_name)
                        self.vector_store.save_document(doc_id, doc)

                if doc_embedding is not None:
                    similarity = cosine_similarity([query_embedding], [doc_embedding])[0][0]
                    similarities.append((doc, similarity))
        else:
            # 3b. Fallback: Dùng mô hình truy xuất văn bản cơ bản (TF-IDF) nếu không có Torch/Embeddings
            try:
                from sklearn.feature_extraction.text import TfidfVectorizer
                from sklearn.metrics.pairwise import cosine_similarity as tfidf_cossim

                corpus = [doc['text'] for doc in all_documents]
                corpus.append(query_text)  # document cuối cùng là câu truy vấn

                vectorizer = TfidfVectorizer().fit_transform(corpus)
                vectors = vectorizer.toarray()

                query_vec = vectors[-1:]  # vector truy vấn
                doc_vecs = vectors[:-1]  # vector tài liệu

                sim_scores = tfidf_cossim(query_vec, doc_vecs)[0]
                # Không lọc cứng theo % ở đây nữa — bước lọc TƯƠNG ĐỐI dùng chung
                # bên dưới (RAG_RELATIVE_THRESHOLD) đã xử lý việc loại tài liệu
                # không liên quan, nhất quán với nhánh embedding.
                for i, doc in enumerate(all_documents):
                    similarities.append((doc, float(sim_scores[i])))
            except Exception:
                # Nếu vẫn lỗi, trở về phương án từ khóa đơn giản nhất
                query_words = set(query_text.lower().split())
                for doc in all_documents:
                    score = sum(1 for w in query_words if len(w) > 3 and w in doc['text'].lower())
                    if score > 0:
                        similarities.append((doc, float(score)))

        # Bước 4: Sắp xếp theo độ tương đồng giảm dần
        similarities.sort(key=lambda x: x[1], reverse=True)

        # Bước 4b: MỤC 14 - NO-EVIDENCE RETRIEVAL
        # LOẠI BỎ hoàn toàn quy tắc ép giữ lại tài liệu đứng đầu (or similarities[:1]).
        # Nếu không có tài liệu hoặc điểm của tài liệu đứng đầu < RAG_LOW_CONFIDENCE_FLOOR,
        # TRẢ VỀ RỖNG [] để LLM không bịa đặt câu trả lời từ tài liệu lạc đề.
        if not similarities:
            return []

        top1_score = similarities[0][1]
        if top1_score < dss_config.RAG_LOW_CONFIDENCE_FLOOR:
            # Sàn tin cậy không đạt -> câu hỏi lạc đề / không có bằng chứng
            return []

        cutoff = top1_score * dss_config.RAG_RELATIVE_THRESHOLD
        similarities = [item for item in similarities if item[1] >= cutoff]

        # Bước 5: Trả về top_k tài liệu phù hợp nhất
        results = []
        for doc, score in similarities[:top_k]:
            doc_out = dict(doc)
            doc_out['relevance_score'] = float(score)
            doc_out['low_confidence'] = False
            results.append(doc_out)
        return results

    # Các cột điểm số trong dataset mẫu là chỉ số tổng hợp (không gắn với 1 môn học cụ
    # thể), nên không thể tìm tài liệu RAG theo môn (Toán/Hóa/Sinh...) từ tên cột thô —
    # ánh xạ sang chủ đề kỹ năng thực sự liên quan để tránh khớp nhầm tài liệu môn học.
    _COLUMN_RAG_TOPIC_HINTS = {
        'diem_giua_ky': 'phương pháp học và ôn tập hiệu quả, kỹ năng làm bài kiểm tra',
        'diem_ky_nay': 'phương pháp học tổng thể, cải thiện kết quả học kỳ',
        'diem_ky_sau': 'phương pháp học tổng thể, cải thiện kết quả học kỳ',
        'diem_du_an': 'kỹ năng làm dự án, làm việc nhóm, quản lý thời gian dự án',
        'so_gio_hoc_tuan': 'quản lý thời gian học tập hàng tuần',
        'ty_le_diem_danh': 'động lực học tập, duy trì thói quen học đều đặn, quản lý stress',
        'gpa_previous': 'phương pháp học tổng thể và duy trì kết quả học tập',
        'final_score': 'phương pháp học tổng thể, cải thiện kết quả học kỳ',
        # Điểm theo chủ đề (TOPIC_SCORE_COLUMNS) — dịch sang đúng từ khóa khớp tag
        # trong Kho tri thức để RAG tìm đúng tài liệu về chủ đề đang yếu.
        'diem_thong_ke': 'xác suất thống kê',
        'diem_xu_ly_du_lieu': 'phân tích dữ liệu, xử lý dữ liệu, làm sạch dữ liệu',
        'diem_truc_quan_hoa': 'trực quan hóa dữ liệu, biểu đồ',
        'diem_machine_learning': 'machine learning, học máy',
        'diem_lap_trinh': 'lập trình, coding, thực hành',
    }

    def _build_rag_query_from_weaknesses(self, student_weaknesses, student_profile=None):
        """Tạo câu truy vấn RAG giàu ngữ cảnh từ danh sách điểm yếu."""
        from dss.core.data_helpers import feature_label

        # A-3: điểm yếu THẬT do ai_advisor.py tạo có dạng
        # "**<Nhãn tiếng Việt>** (SV: x, TB lớp: y)" — NHÃN, không phải tên cột kỹ
        # thuật — nên tra thẳng theo _COLUMN_RAG_TOPIC_HINTS (khóa = tên cột) không
        # bao giờ khớp, là code chết trong luồng thật. Tra thêm theo NHÃN tiếng Việt
        # (feature_label(col)) để khớp đúng định dạng thật; vẫn giữ tra theo tên cột
        # kỹ thuật để tương thích ngược với nơi gọi truyền thẳng tên cột.
        label_hints = {feature_label(col).strip().lower(): hint for col, hint in self._COLUMN_RAG_TOPIC_HINTS.items()}
        cleaned_topics = []
        for weakness in student_weaknesses or []:
            base = str(weakness).split("(")[0].strip().strip("*").strip().lower()
            # Nếu là tên cột/nhãn điểm số tổng hợp (không phải tên môn học), dịch
            # sang chủ đề kỹ năng liên quan để RAG không khớp nhầm sang tài liệu
            # môn học cụ thể.
            base = self._COLUMN_RAG_TOPIC_HINTS.get(base) or label_hints.get(base) or base
            if base and base not in cleaned_topics:
                cleaned_topics.append(base)

        if not cleaned_topics:
            cleaned_topics = ["quản lý thời gian", "phương pháp học hiệu quả"]

        profile = student_profile or {}
        risk_level = profile.get("risk_level", "trung bình")
        progress_note = profile.get("progress_note", "chưa có dữ liệu tiến bộ rõ ràng")
        return (
            f"Tư vấn kế hoạch học tập cá nhân hóa cho sinh viên có rủi ro {risk_level}. "
            f"Các điểm yếu chính: {', '.join(cleaned_topics[:5])}. "
            f"Tiến bộ gần đây: {progress_note}. "
            "Ưu tiên tài liệu giúp cải thiện GPA và kỹ năng tự học."
        )

    def find_relevant_documents(
        self, query, top_k=3, embedding_model_name="sentence-transformers/all-MiniLM-L6-v2", hf_token=None
    ):
        """Wrapper cho find_relevant_documents_rag."""
        return self.find_relevant_documents_rag(
            query_text=query,
            top_k=top_k,
            embedding_model_name=embedding_model_name,
            hf_token=hf_token,
            use_warehouse_data=True,  # Default to True for advanced RAG
        )
