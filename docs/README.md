# Tài liệu EduDSS

| Thư mục | Nội dung |
|---|---|
| `ai/` | Kiến trúc tầng AI: định tuyến 3 tầng (`AI_ROUTING_MATRIX.md`), điều phối agent, ngân sách token, nhật ký quyết định, khả năng chịu lỗi, kiểm toán cache. |
| `architecture/` | Kiến trúc hiện hành (`ARCHITECTURE.md`, bản nháp), lộ trình và phác thảo kiến trúc quy mô lớn. |
| `database/` | Schema PostgreSQL: danh sách bảng, sơ đồ quan hệ, RLS, chuỗi migration (`SCHEMA.md`, bản nháp). |
| `operations/` | Vận hành: sao lưu/khôi phục, quy trình phát hành, khôi phục Streamlit, xử lý dữ liệu cá nhân trong lịch sử git, chạy nhiều tiến trình app (`SCALING.md`). |
| `planning/` | Kế hoạch, danh sách việc cần làm (TODO) và ghi chép quá trình phát triển (lịch sử, không phải đặc tả hiện hành). |
| `requirements/` | Yêu cầu sản phẩm (bản nháp): `PRD.md`, phạm vi bản đầu `MVP_SCOPE.md`, tiêu chí nghiệm thu `ACCEPTANCE_CRITERIA.md`. |
| `security/` | Checklist bảo mật bước 7 và rủi ro còn tồn tại (`SECURITY_CHECKLIST.md`). |
| `legal/` | Bản nháp thông báo xử lý dữ liệu cá nhân + câu hỏi cho luật sư (`PRIVACY_NOTICE_DRAFT.md`), **chưa được duyệt**. |
| `testing/` | Báo cáo kiểm thử hệ thống bước 8 (`STEP8_SYSTEM_TEST_REPORT.md`): PostgreSQL thật, sao lưu/khôi phục, thử tải 50 phiên. |
| `ux/` | Bản đồ màn hình theo vai trò (`SCREEN_MAP.md`, bản nháp). |
| `DECISIONS.md` | 8 quyết định kỹ thuật chính, mỗi quyết định gồm: vấn đề, phương án đã cân nhắc, lý do chọn, ưu và hạn chế, nếu làm tiếp sẽ đổi gì. |
| `CONVENTIONS.md` | Quy tắc đặt tên, lint/format, nhánh và commit. |
| `TRANG_THAI_10_BUOC.md` | Trạng thái theo quy trình 10 bước (08/12/2026): bằng chứng, việc còn thiếu, 13 tiêu chí chưa có bằng chứng, kết quả chạy test/eval. |

Báo cáo kiểm thử/nghiệm thu nằm ở `../reports/`. Các báo cáo đó là bản chụp tại thời điểm viết;
một số đường dẫn cũ trong đó đã được cập nhật sang vị trí mới trong `docs/`.
