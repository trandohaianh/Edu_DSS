"""Kho tri thức mẫu viết sẵn trong mã (tài liệu học tập và khoá học) của `MultiAIProvider`.

Đây là nguồn RAG cũ, chưa qua kiểm duyệt; tư vấn AI hiện trích dẫn qua kho tri thức thật
(`dss/services/rag_service.py`). Tách từ `dss/core/models.py`; đường import cũ `from dss.core.models import ...` vẫn dùng được.
"""

from __future__ import annotations


class KnowledgeBaseMixin:
    """Phần kho tri thức mẫu của `MultiAIProvider` (dss/core/models.py)."""

    def _init_enhanced_knowledge_base(self):
        """
        Khởi tạo knowledge base mở rộng về tài liệu và môn học.

        Knowledge base chứa:
        - documents: Danh sách tài liệu học tập với title, content, tags, subject
        - courses: Danh sách khóa học gợi ý

        Mỗi document có:
        - id: Mã định danh duy nhất
        - title: Tiêu đề tài liệu
        - content: Nội dung hướng dẫn học tập
        - tags: Các từ khóa để tìm kiếm
        - subject: Môn học liên quan
        """
        GEN_REF = "Tổng hợp từ kinh nghiệm giảng dạy và nguyên tắc học tập phổ biến — không gắn với một nghiên cứu/tác giả cụ thể."
        return {
            "documents": [  # Danh sách tài liệu học tập
                {
                    "id": "doc_001",
                    "title": "Hướng dẫn học Toán cao cấp",
                    "content": "Toán cao cấp yêu cầu nắm vững kiến thức cơ bản về đại số và giải tích. Nên làm bài tập thường xuyên, tham gia nhóm học tập. Tập trung vào việc hiểu bản chất công thức thay vì học thuộc lòng.",
                    "tags": ["toán", "đại số", "giải tích", "toán cao cấp"],
                    "subject": "toán",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_002",
                    "title": "Cải thiện điểm Lập trình",
                    "content": "Lập trình cần thực hành nhiều. Làm các bài tập từ dễ đến khó, đọc code mẫu, tham gia các dự án nhỏ. Học từ lỗi và debug code thường xuyên.",
                    "tags": ["lập trình", "coding", "thực hành", "programming"],
                    "subject": "lập trình",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_003",
                    "title": "Kỹ năng quản lý thời gian",
                    "content": "Lập lịch học tập hàng tuần, ưu tiên các môn khó, dành thời gian ôn tập đều đặn mỗi ngày. Sử dụng kỹ thuật Pomodoro để tập trung.",
                    "tags": ["quản lý thời gian", "kỹ năng học tập", "time management"],
                    "subject": "kỹ năng",
                    "reference": "Kỹ thuật Pomodoro — Francesco Cirillo (cuối thập niên 1980s), mô tả trong 'The Pomodoro Technique' (Cirillo, 2006).",
                    # NHÓM F (F-0b CONFIRMED): trước đây gán cứng "status": "APPROVED"
                    # ở đây — KHÔNG có người duyệt hay bản ghi duyệt nào thật, tự nhận
                    # "đã kiểm duyệt CẤP TỔ CHỨC" bằng code. Đã đổi "status" thành
                    # "DRAFT" (trung thực: chưa có quy trình duyệt cấp tổ chức nào
                    # thật sự chạy qua đây) — tài liệu này đã được sao chép vào kho
                    # tri thức thật qua `legacy_knowledge_seed.py` với status=
                    # PENDING_REVIEW, CHỈ trở thành nguồn trích dẫn hợp lệ SAU KHI
                    # Admin duyệt THẬT qua `document_approval_service` (có audit log).
                    # `source_verified` GIỮ NGUYÊN True — đây là khái niệm KHÁC (xem
                    # `source_classification.classify_document`): "nội dung có trích
                    # dẫn nguồn thật/kiểm chứng được" (kỹ thuật Pomodoro của Cirillo
                    # LÀ một nguồn có thật, độc lập với việc hệ thống EduDSS đã duyệt
                    # tài liệu hay chưa) — không đổi để không phá vỡ
                    # test_rag_source_governance.py (đếm 4/19 tài liệu có nguồn thật).
                    "status": "DRAFT",
                    "source_verified": True,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_004",
                    "title": "Phương pháp học hiệu quả",
                    "content": "Sử dụng kỹ thuật Pomodoro, học nhóm, tóm tắt kiến thức bằng sơ đồ tư duy, giải thích lại cho người khác. Áp dụng phương pháp Feynman.",
                    "tags": ["phương pháp học", "kỹ năng", "study methods"],
                    "subject": "kỹ năng",
                    "reference": "Kỹ thuật Pomodoro — Francesco Cirillo (Cirillo, 2006); Kỹ thuật Feynman — đặt theo triết lý học/giảng dạy của nhà vật lý Richard Feynman, phổ biến trong cộng đồng tự học như phương pháp 'học bằng cách dạy lại'.",
                    # NHÓM F (F-0b): "status" đổi APPROVED -> DRAFT (xem giải thích
                    # đầy đủ ở doc_003 phía trên). "source_verified" GIỮ NGUYÊN True
                    # — khái niệm khác (nguồn trích dẫn có thật), không phải "đã được
                    # EduDSS duyệt".
                    "status": "DRAFT",
                    "source_verified": True,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_005",
                    "title": "Cải thiện điểm Vật lý",
                    "content": "Vật lý cần hiểu bản chất hiện tượng, không chỉ học thuộc công thức. Làm nhiều bài tập ứng dụng, xem video minh họa, thực hành thí nghiệm.",
                    "tags": ["vật lý", "khoa học", "physics"],
                    "subject": "vật lý",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_006",
                    "title": "Học tốt môn Hóa học",
                    "content": "Hóa học cần nắm vững bảng tuần hoàn, hiểu phản ứng hóa học. Làm nhiều bài tập tính toán, học thuộc công thức quan trọng, thực hành thí nghiệm.",
                    "tags": ["hóa học", "chemistry", "khoa học"],
                    "subject": "hóa học",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_007",
                    "title": "Cải thiện kỹ năng đọc hiểu",
                    "content": "Đọc hiểu cần luyện tập thường xuyên. Đọc nhiều loại tài liệu, tóm tắt nội dung, trả lời câu hỏi về bài đọc, học từ vựng mới.",
                    "tags": ["đọc hiểu", "reading", "kỹ năng"],
                    "subject": "ngôn ngữ",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_008",
                    "title": "Học tốt môn Lịch sử",
                    "content": "Lịch sử cần tạo dòng thời gian, liên kết các sự kiện, học theo chủ đề. Sử dụng sơ đồ tư duy, đọc thêm tài liệu tham khảo.",
                    "tags": ["lịch sử", "history", "xã hội"],
                    "subject": "lịch sử",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_009",
                    "title": "Cải thiện Tiếng Anh / ngoại ngữ",
                    "content": "Học ngoại ngữ hiệu quả cần luyện đều 4 kỹ năng (nghe, nói, đọc, viết) thay vì chỉ học ngữ pháp. Nghe podcast/xem phim có phụ đề 15-20 phút/ngày, ghi chú từ vựng theo chủ đề (không học từ đơn lẻ), luyện nói phản xạ qua ứng dụng hoặc bạn học, làm đề thi thử để quen dạng bài. Ưu tiên input dễ hiểu (i+1) — tài liệu chỉ khó hơn trình độ hiện tại một chút.",
                    "tags": ["tiếng anh", "ngoại ngữ", "english", "ngôn ngữ"],
                    "subject": "tiếng anh",
                    "reference": "Giả thuyết Đầu vào (Input Hypothesis, 'i+1') — Stephen Krashen, 'The Input Hypothesis: Issues and Implications' (1985).",
                    # NHÓM F (F-0b): "status" đổi APPROVED -> DRAFT (xem giải thích
                    # đầy đủ ở doc_003 phía trên). "source_verified" GIỮ NGUYÊN True
                    # — khái niệm khác (nguồn trích dẫn có thật), không phải "đã được
                    # EduDSS duyệt".
                    "status": "DRAFT",
                    "source_verified": True,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_010",
                    "title": "Học tốt môn Sinh học",
                    "content": "Sinh học cần hiểu cơ chế (tại sao) chứ không chỉ thuộc thuật ngữ. Vẽ lại sơ đồ quá trình (vd. quang hợp, hô hấp tế bào, di truyền) bằng tay để nhớ lâu hơn đọc suông. Liên hệ kiến thức với ví dụ thực tế trong cơ thể/tự nhiên. Làm bài tập di truyền học (Mendel, phả hệ) đều đặn vì đây là dạng hay mất điểm nhất.",
                    "tags": ["sinh học", "biology", "khoa học"],
                    "subject": "sinh học",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_011",
                    "title": "Kỹ năng làm bài kiểm tra và thi cử",
                    "content": "Trước khi làm bài: đọc lướt toàn bộ đề 2-3 phút để phân bổ thời gian theo điểm số từng câu, làm câu chắc ăn trước để tránh mất điểm oan vì hết giờ. Với trắc nghiệm: loại trừ đáp án sai rõ ràng trước, không bỏ trống. Với tự luận: viết dàn ý nhanh trước khi viết chi tiết để không lạc đề. Dành 5-10 phút cuối để rà lại lỗi sai sót (đọc nhầm đề, tính nhầm dấu).",
                    "tags": ["kỹ năng thi cử", "làm bài kiểm tra", "exam skills", "kỹ năng"],
                    "subject": "kỹ năng",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_012",
                    "title": "Quản lý stress và tâm lý học tập",
                    "content": "Áp lực điểm số kéo dài dễ dẫn tới burnout, giảm hiệu suất học ngược lại. Nên chia nhỏ mục tiêu lớn thành các cột mốc ngắn hạn để có cảm giác tiến bộ thường xuyên, ngủ đủ 7-8 tiếng (thiếu ngủ làm giảm khả năng ghi nhớ rõ rệt), dành 10-15 phút/ngày cho vận động nhẹ hoặc hít thở để giảm căng thẳng. Nếu cảm thấy quá tải kéo dài, nên chia sẻ với giảng viên/cố vấn học tập thay vì tự chịu đựng.",
                    "tags": ["stress", "tâm lý", "áp lực học tập", "kỹ năng", "sức khỏe tinh thần"],
                    "subject": "kỹ năng",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_013",
                    "title": "Kỹ năng thuyết trình và làm việc nhóm",
                    "content": "Thuyết trình tốt cần cấu trúc rõ (mở đầu nêu vấn đề - thân bài giải quyết - kết luận tóm tắt), luyện nói trước gương hoặc quay video để tự sửa. Khi làm việc nhóm: phân chia đầu việc rõ ràng theo thế mạnh từng người, thống nhất deadline từng phần trước deadline chung, họp ngắn định kỳ để theo dõi tiến độ thay vì dồn việc tới sát hạn.",
                    "tags": ["thuyết trình", "làm việc nhóm", "presentation", "teamwork", "kỹ năng"],
                    "subject": "kỹ năng",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_014",
                    "title": "Cải thiện Xác suất thống kê",
                    "content": "Xác suất thống kê hay bị nhầm vì thuật ngữ trừu tượng. Nên học qua ví dụ thực tế (tung xúc xắc, khảo sát mẫu) trước khi học công thức tổng quát, phân biệt rõ các khái niệm hay gây nhầm lẫn (phương sai vs độ lệch chuẩn, xác suất có điều kiện vs xác suất đồng thời). Luyện tập với dữ liệu thật (vd. bảng điểm lớp) để thấy ý nghĩa số liệu thay vì chỉ tính toán máy móc.",
                    "tags": ["xác suất", "thống kê", "statistics", "toán"],
                    "subject": "toán",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_015",
                    "title": "Kỹ năng viết luận và báo cáo học thuật",
                    "content": "Viết luận/báo cáo cần luận điểm rõ ràng ngay từ đoạn mở đầu, mỗi đoạn thân bài chỉ nên triển khai một ý chính kèm dẫn chứng cụ thể. Tránh lặp ý, câu quá dài; đọc lại và cắt bớt câu thừa sau khi viết xong bản nháp. Luôn trích dẫn nguồn tham khảo rõ ràng để tránh đạo văn không cố ý.",
                    "tags": ["viết luận", "báo cáo", "writing", "học thuật", "kỹ năng"],
                    "subject": "kỹ năng",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_016",
                    "title": "Kỹ năng tự học và nghiên cứu tài liệu",
                    "content": "Tự học hiệu quả cần biết chọn lọc nguồn đáng tin cậy (giáo trình, bài báo khoa học) thay vì chỉ đọc tóm tắt trên mạng. Ghi chú theo phương pháp Cornell hoặc sơ đồ tư duy để dễ ôn lại. Đặt câu hỏi khi đọc ('tại sao', 'nếu khác đi thì sao') thay vì đọc thụ động — đây là cách nhớ sâu hơn học vẹt. Định kỳ ôn lại theo nguyên tắc lặp lại ngắt quãng (spaced repetition) thay vì học dồn trước kỳ thi.",
                    "tags": ["tự học", "nghiên cứu", "self-study", "kỹ năng", "phương pháp học"],
                    "subject": "kỹ năng",
                    "reference": "Phương pháp ghi chú Cornell — Walter Pauk, Đại học Cornell, 'How to Study in College' (1962); Lặp lại ngắt quãng (spaced repetition) — dựa trên nghiên cứu đường cong quên (forgetting curve) của Hermann Ebbinghaus (1885), sau này phát triển thành các hệ thống ôn tập thuật toán (vd. SuperMemo).",
                    # NHÓM F (F-0b): "status" đổi APPROVED -> DRAFT (xem giải thích
                    # đầy đủ ở doc_003 phía trên). "source_verified" GIỮ NGUYÊN True
                    # — khái niệm khác (nguồn trích dẫn có thật), không phải "đã được
                    # EduDSS duyệt".
                    "status": "DRAFT",
                    "source_verified": True,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_017",
                    "title": "Cơ sở dữ liệu và phân tích dữ liệu",
                    "content": "Học cơ sở dữ liệu cần thực hành viết truy vấn SQL thường xuyên thay vì chỉ học lý thuyết chuẩn hóa. Bắt đầu từ SELECT/JOIN cơ bản, sau đó tới subquery và tối ưu truy vấn. Với phân tích dữ liệu: luyện làm sạch dữ liệu thật (dữ liệu thiếu, trùng lặp, sai định dạng) trước khi phân tích, vì đây là bước tốn thời gian nhất trong thực tế nhưng ít được dạy kỹ ở trường.",
                    "tags": ["cơ sở dữ liệu", "sql", "phân tích dữ liệu", "xử lý dữ liệu", "database", "lập trình"],
                    "subject": "lập trình",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_018",
                    "title": "Trực quan hóa dữ liệu (Data Visualization)",
                    "content": "Trực quan hóa dữ liệu yếu thường do chọn sai loại biểu đồ cho câu hỏi cần trả lời. Luyện theo từng mục đích cụ thể: so sánh giữa các nhóm dùng biểu đồ cột, xu hướng theo thời gian dùng biểu đồ đường, phân bố một biến dùng histogram/boxplot, quan hệ giữa 2 biến số dùng scatter plot. Thực hành vẽ lại 1 bộ dữ liệu quen thuộc (ví dụ điểm số lớp mình) bằng nhiều loại biểu đồ khác nhau để thấy loại nào truyền tải thông tin rõ nhất, tránh biểu đồ rối mắt (quá nhiều màu/nhãn không cần thiết).",
                    "tags": ["trực quan hóa", "visualization", "biểu đồ", "data visualization", "phân tích dữ liệu"],
                    "subject": "phân tích dữ liệu",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
                {
                    "id": "doc_019",
                    "title": "Machine Learning cơ bản",
                    "content": "Machine Learning cơ bản hay bị rối vì học công thức toán trước khi hiểu trực giác. Nên bắt đầu từ việc phân biệt rõ 2 nhóm bài toán chính (hồi quy dự đoán số liên tục, phân loại dự đoán nhãn rời rạc), thực hành với 1-2 mô hình đơn giản trước (Linear/Logistic Regression, Decision Tree) trước khi học mô hình phức tạp. Luôn tự hỏi 3 câu khi đánh giá mô hình: mô hình có học quá khớp dữ liệu train không (overfitting), tập test đã tách riêng khỏi tập train chưa, và metric đánh giá có phù hợp với bài toán không (ví dụ Accuracy dễ gây hiểu lầm với dữ liệu mất cân bằng lớp).",
                    "tags": ["machine learning", "học máy", "mô hình dự đoán", "overfitting", "phân loại", "hồi quy"],
                    "subject": "machine learning",
                    "reference": GEN_REF,
                    "status": "DRAFT",
                    "source_verified": False,
                    "permission_scope": "student_learning",
                },
            ],
            "courses": [
                {
                    "id": "course_001",
                    "name": "Toán cơ bản",
                    "description": "Khóa học bổ trợ toán cơ bản cho sinh viên yếu",
                    "difficulty": "beginner",
                },
                {
                    "id": "course_002",
                    "name": "Lập trình Python",
                    "description": "Khóa học lập trình Python từ cơ bản đến nâng cao",
                    "difficulty": "intermediate",
                },
                {
                    "id": "course_003",
                    "name": "Kỹ năng học tập",
                    "description": "Khóa học về phương pháp và kỹ năng học tập hiệu quả",
                    "difficulty": "beginner",
                },
                {
                    "id": "course_004",
                    "name": "Tiếng Anh giao tiếp học thuật",
                    "description": "Khóa học tiếng Anh tập trung kỹ năng đọc-viết học thuật và giao tiếp cơ bản",
                    "difficulty": "beginner",
                },
                {
                    "id": "course_005",
                    "name": "Xác suất thống kê ứng dụng",
                    "description": "Khóa học xác suất thống kê qua ví dụ thực tế, ít nặng lý thuyết hàn lâm",
                    "difficulty": "intermediate",
                },
                {
                    "id": "course_006",
                    "name": "SQL & Phân tích dữ liệu cơ bản",
                    "description": "Khóa học thực hành truy vấn SQL và làm sạch dữ liệu cho người mới bắt đầu",
                    "difficulty": "beginner",
                },
            ],
        }
