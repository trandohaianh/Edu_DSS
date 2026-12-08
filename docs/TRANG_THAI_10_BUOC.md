# EduDSS — Trạng thái theo quy trình 10 bước

> **Trạng thái:** rà soát ngày 08/12/2026 trên nhánh `fix/concurrency-limits`, commit `f872466`, cây làm việc sạch.
> Máy phát triển Windows 11, Python 3.12.4. Đây là **ảnh chụp tại thời điểm**, không phải cam kết; số liệu hiệu năng chỉ
> dùng để so sánh.
> Liên quan: [requirements/ACCEPTANCE_CRITERIA.md](requirements/ACCEPTANCE_CRITERIA.md) ·
> [security/SECURITY_CHECKLIST.md](security/SECURITY_CHECKLIST.md) ·
> [testing/STEP8_SYSTEM_TEST_REPORT.md](testing/STEP8_SYSTEM_TEST_REPORT.md)

Quy trình: 1 Yêu cầu → 2 Kiến trúc → 3 CSDL → 4 UI/UX → 5 Dựng dự án → 6 Tính năng → 7 Bảo mật → 8 Kiểm thử →
9 Triển khai → 10 Bảo trì. Cột "Trạng thái" dùng một trong: *đã viết*, *đã chạy*, *test đạt*, *đã triển khai*,
*chủ dự án nghiệm thu*. Chỉ ghi bằng chứng là tệp đã mở kiểm ngày 08/12/2026.

## 1. Bảng trạng thái

| Bước | Đầu ra cần có | Bằng chứng trong repo | Trạng thái | Còn thiếu | Ai làm |
|---|---|---|---|---|---|
| 1. Yêu cầu | PRD, phạm vi bản đầu, tiêu chí nghiệm thu | `docs/requirements/PRD.md`, `MVP_SCOPE.md`, `ACCEPTANCE_CRITERIA.md` | Đã viết | 13 tiêu chí ghi "Chưa có bằng chứng" (mục 2); chưa có biên bản nghiệm thu | Chủ dự án |
| 2. Kiến trúc | Sơ đồ thành phần, lý do chọn | `docs/architecture/ARCHITECTURE.md` (bản nháp), `docs/DECISIONS.md` (8 quyết định) | Đã viết | `ARCHITECTURE.md` còn ghi "bản nháp chờ duyệt" | Chủ dự án duyệt |
| 3. CSDL | Schema, khoá, RLS, migration, sao lưu | `docs/database/SCHEMA.md`; 12 migration trong `dss/db/migrations/versions/` (head `b3d71e5a9c20`); `ops/backup_recovery.py` | Test đạt (SQLite/chế độ tệp và PostgreSQL 16 + pgvector thử dùng một lần, 08/12/2026) | Đã sửa 08/12/2026: migration `b3d71e5a9c20` đã chạy trên PostgreSQL 16 (`upgrade head`, `migration_check verify`, `roundtrip` đạt, 56/56 bảng). Còn: người nghiệm thu đối chiếu AC-BM-06 | Kỹ thuật |
| 4. UI/UX | Bản đồ màn hình, trạng thái trống/lỗi, khổ hẹp | `docs/ux/SCREEN_MAP.md` (bản nháp), `ui_reference/`, test AppTest các trang | Đã chạy (chụp màn hình sáng/tối/375 px ngày 08/12/2026) | `SCREEN_MAP.md` chưa có phần phản hồi sau bài làm; chưa thử trên điện thoại thật | Kỹ thuật |
| 5. Dựng dự án | Git, cấu trúc, README, `.gitignore`, `.env.example`, lint | `README.md`, `pyproject.toml`, `Dockerfile`, `.github/workflows/lint-test.yml`, `tools/secret_scan.py` | Test đạt: ruff format sạch, 438 cảnh báo (bằng baseline), F821/E9 = 0, quét bí mật 0 phát hiện | Đã sửa 08/12/2026: môi trường dev riêng `.venv` trong repo (cách `CHAY.bat` tạo) cài đúng `requirements.lock.txt`: Streamlit 1.54.0, torch 2.10.0+cpu, `pip check` sạch, chỉ thừa `colorama`, `setuptools`. Còn: lock vẫn ghim Pillow 12.3.0 (chưa vá, chờ chủ dự án quyết nâng Streamlit) | Kỹ thuật |
| 6. Tính năng | Tính năng MVP theo tiêu chí | `dss/` (24 trang, 85 module dịch vụ); phản hồi sau bài làm (`dss/services/assessment_feedback.py`, commit `2477180`) | Test đạt | AC-SV-08 (quy tắc "G1 < 10" trên màn cảnh báo), AC-GV-03, AC-GV-06 chưa có biên bản | Kỹ thuật, chủ dự án thử |
| 7. Bảo mật | Checklist, rủi ro còn lại, pháp lý dữ liệu cá nhân | `docs/security/SECURITY_CHECKLIST.md`, `docs/legal/PRIVACY_NOTICE_DRAFT.md` | Một phần | Đã sửa 08/12/2026: mã SV dạng ngắn (vd. `SV001`, `sv001`, `SV-012`, `MSSV: 4821`) và mã có trong dữ liệu đang nạp được che trước khi gửi AI, ở câu hỏi, lịch sử chat, bối cảnh và tài liệu RAG (`privacy_service.mask_student_ids`; `tests/test_privacy_short_student_id.py`). Còn: Pillow 12.3.0; luật sư chưa duyệt | Kỹ thuật, luật sư |
| 8. Kiểm thử | Unit, tích hợp, E2E, phân quyền, hiệu năng, sao lưu/khôi phục | `tests/` (222 tệp `test_*.py`), `evals/`, `docs/testing/STEP8_SYSTEM_TEST_REPORT.md` | Test đạt một phần (mục 3) | Eval báo FAIL một chỉ số công bằng: đã tìm ra nguyên nhân (baseline cũ, mục 3), chờ chủ dự án quyết cập nhật baseline. Đã sửa 08/12/2026: nhóm test PostgreSQL đã chạy (mục 3). Còn: `test_concurrency_capacity` dao động quanh ngưỡng p95 500 ms; AC-ML-08, AC-ML-11 | Kỹ thuật |
| 9. Triển khai | Hosting, HTTPS, biến môi trường, DB production, backup, giám sát, rollback | `deploy/production/`, `deploy/cloud/`, `deploy/standalone/`, `docs/operations/` | Đã viết | Chưa có máy chủ và tên miền thật; AC-BM-11, AC-BM-12 | Chủ dự án |
| 10. Bảo trì | Job định kỳ, giám sát, quy trình phát hành | `ops/pipeline.py`, `monitoring/`, `docs/operations/RELEASE_PROCESS.md` | Đã chạy (4 job chạy thử trên thư mục dữ liệu tạm) | Chưa nối Prometheus/cảnh báo thật; AC-ML-12 (dữ liệu sinh viên thật) | Kỹ thuật, nhà trường |

## 2. 13 tiêu chí "Chưa có bằng chứng" trong `ACCEPTANCE_CRITERIA.md`

Trạng thái trong `ACCEPTANCE_CRITERIA.md` **chưa đổi**: đổi là việc của người nghiệm thu. Cột "Kiểm ngày 08/12/2026"
chỉ ghi điều đã chạy hoặc đã mở xem.

| Tiêu chí | Bước | Kiểm ngày 08/12/2026 |
|---|---|---|
| AC-SV-08 quy tắc "G1 < 10" cạnh mô hình | 6 | Chuỗi chỉ có ở `evals/run_evals.py:595`, chưa có trong `dss/`. Eval: ở giữa kỳ quy tắc recall 88 %, mô hình 81,6 % |
| AC-GV-03 tìm mã SV → Trợ lý AI | 6 | Chưa có biên bản |
| AC-GV-05 giảng viên không đổi được Production | 6 | `tests/test_rbac.py::test_model_registry_promote_is_admin_only` đạt |
| AC-GV-06 xuất dự đoán hàng loạt | 6 | Chưa có biên bản |
| AC-GV-08 chỉ duyệt tài liệu môn mình dạy | 6 | `tests/test_document_approval_service.py::test_lecturer_cannot_approve_course_they_do_not_teach` đạt |
| AC-BM-06 RLS cho `rag_chunks`, `model_metrics` | 3 | Chạy lại 08/12/2026 trên PostgreSQL 16 thử dùng một lần với role ứng dụng không phải superuser: `tests/test_db_row_level_security.py`, `tests/test_model_registry_audit_rls.py` và các test RLS khác đạt. Người nghiệm thu cần đối chiếu từng bảng |
| AC-BM-09 đăng nhập Google không tự cấp quyền | 7 | `tests/test_fullstack_google_signin.py` 13 test đạt |
| AC-BM-11 chứng chỉ Let's Encrypt thật | 9 | Cần tên miền thật |
| AC-BM-12 khôi phục vào CSDL trống trên schema hiện tại | 9 | 08/12/2026: `tests/test_backup_recovery_integration.py` đạt trên PostgreSQL 16 (sao lưu CSDL nguồn đã migrate tới `b3d71e5a9c20`, khôi phục vào CSDL trống, kiểm pgvector, RLS, đọc bằng role ứng dụng). Ở chế độ tệp `restore_drill = VERIFIED` |
| AC-ML-08 RAG embedding tiếng Việt có số đo và ngưỡng | 8 | Có số đo đầu tiên: `all-MiniLM-L6-v2` recall@5 0,913, MRR 0,862 (TF-IDF: 0,957 / 0,957). Chưa có ngưỡng; mô hình đa ngôn ngữ chưa nạp được (máy ngoại tuyến) |
| AC-ML-11 tập an toàn do bên thứ ba viết | 8 | Chưa có |
| AC-ML-12 kiểm định trên sinh viên thật | 10 | Chưa có |
| AC-ML-14 nhãn "do AI tạo" + dữ liệu gửi đi đã bút danh hoá | 7 | Một phần: nhãn ở `dss/tabs/home.py:558`; các test khử PII đạt. Đã sửa 08/12/2026: mã SV dạng ngắn bị che; test đầu-cuối bắt prompt gửi tới cổng gọi AI giả (chat Tư vấn AI, Giải thích bài học) và kiểm không còn mã SV |

## 3. Kết quả chạy ngày 08/12/2026

| Hạng mục | Lệnh | Kết quả |
|---|---|---|
| Bộ test như CI | `python -m pytest tests --ignore=tests/e2e --ignore=tests/load -q -rfE -p no:cacheprovider` | 1.655 đạt, 186 bỏ qua (chủ yếu cần PostgreSQL/Docker hoặc thư viện tuỳ chọn), 0 hỏng; 701 giây |
| E2E trình duyệt | `python -m pytest tests/e2e` (Playwright, tự bật app với thư mục dữ liệu riêng) | 54 đạt, 0 hỏng; 725 giây |
| Lint | ruff 0.14.5 như CI | Format sạch 455 tệp; 438 cảnh báo; F821/E9 = 0 |
| Quét bí mật | `python tools/secret_scan.py` | 0 phát hiện |
| Eval đầy đủ | `python evals/run_evals.py` | **FAIL** một chỉ số: `ml_real_start_recall_gap_sex` 0,1133 → 0,1851 (dung sai 0,03; vẫn dưới trần 0,25 của AC-ML-06). Các chỉ số khác bằng hoặc tốt hơn baseline. **Nguyên nhân (tìm ra 08/12/2026):** baseline ghi ngày 16/11/2026, trước một bản sửa nhận diện cột mã: luật cũ coi mọi cột có chuỗi con `id` là cột định danh nên bỏ nhầm cột `paid` (học thêm có trả phí) của bộ UCI; luật mới (`is_identifier_column`, `dss/core/target_utils.py`) giữ lại cột này, mô hình đổi (AUC đầu kỳ 0,792 → 0,804, recall 0,824 → 0,840) nhưng baseline chưa đo lại. Bằng chứng: chạy mã hiện tại mà bỏ cột `paid` cho lại đúng 0,1133; số đo tất định (lặp lại cho cùng số, cùng kết quả trên hai môi trường Python). Dao động theo cách chia: 10 bộ 5 seed khác (6–55) cho 0,087–0,293, trung bình 0,171, độ lệch chuẩn 0,061, gấp đôi dung sai 0,03. Không phải lỗi mã; baseline và dung sai chưa đổi (chờ chủ dự án) |
| Dự đoán lô 20.000 bản ghi | `pytest tests/load -s` | 2,53 giây, 7.917 bản ghi/giây (AC-HN-01 đạt lần này); 3 test cần PostgreSQL bỏ qua |
| Test như CI + PostgreSQL (chạy lại 08/12/2026) | như dòng đầu, thêm PostgreSQL 16 + pgvector trong container thử dùng một lần (role chủ + role ứng dụng `NOSUPERUSER NOBYPASSRLS`; đặt `DATABASE_URL`, `DATABASE_APP_ROLE_URL`, `WORKSTREAM_{AB,B,C,D,ONBOARDING}_{OWNER,DATABASE}_URL`, `EDUDSS_PLATFORM_TEST_*`, `EDUDSS_BOOTSTRAP_TEST_*`, `PHASE13_*`); môi trường đúng lock | 1.831 đạt, 11 bỏ qua (cần hệ thống staging đang chạy, `.env` cục bộ, hoặc bố cục monorepo), 1 hỏng do môi trường: test sao lưu cần CSDL nguồn/đích mới tinh mà lượt trước đã ghi vào; tạo lại hai CSDL thì đạt. Lỗi thật tìm ra và đã sửa 08/12/2026: chạy Alembic trong cùng tiến trình tắt mọi logger `dss.*` (`fileConfig` mặc định `disable_existing_loggers=True` trong `dss/db/migrations/env.py`), làm `test_postgres_mode_without_organization_id_still_warns` hỏng theo thứ tự chạy; test mới `tests/test_alembic_env_keeps_app_loggers.py` |
| Migration trên PostgreSQL (08/12/2026) | `alembic upgrade head`, `ops.migration_check verify`, `ops.migration_check roundtrip --confirm-disposable-database`; `bash tools/validate_migration_isolated_postgres.sh` | Đạt: head `b3d71e5a9c20`, 56/56 bảng; roundtrip đạt; script cô lập: 81 đạt, 25 bỏ qua (chỉ đặt `DATABASE_URL`), tự dọn container |
| Tải trên PostgreSQL (08/12/2026) | `pytest tests/load -s` (đủ biến PostgreSQL) | 3 đạt, 1 hỏng lần đầu: `test_concurrency_capacity` ở mức 10 luồng p95 557 ms > SLO 500 ms (chỉ 50 thao tác, lượt đầu); chạy lại 2 lần: p95 378 ms và 293 ms, đạt. Soak 300 giây, 10 luồng: 51.560 thao tác, 0 lỗi, p95 81 ms. Lưu ý: test tải ghi đè tệp bằng chứng đã commit trong `reports/production_readiness/workstream_d_evidence/` |
| Job vận hành | `python -m ops.pipeline run <job>` trên thư mục dữ liệu tạm | `data_quality`, `kpi_snapshot`, `backup` (khôi phục thử VERIFIED), `retention`: cả 4 `ok` |
| Giả lập LMS/CMS | `python simulator/lms_cms_simulator.py` | `/health` ok; token sai tổ chức → 403; không token → 401 |

Chưa chạy được trong lần này (lý do: cần máy chủ triển khai): `tools/browser_load_test.py` (50 phiên). Các mục PostgreSQL
+ RLS, `tools/validate_migration_isolated_postgres.sh`, `tests/load/test_concurrency_capacity.py`, `tests/load/test_soak.py`
đã chạy 08/12/2026 (các dòng ghi ngày 08/12/2026 ở trên).

## 4. Việc tiếp theo theo thứ tự

1. Đã sửa 08/12/2026: che mã SV dạng ngắn trước khi gửi AI (`dss/services/privacy_service.py`,
   `dss/services/prompt_security.py`); test viết trước, chạy đỏ rồi mới sửa.
2. Eval: nguyên nhân đã rõ (baseline đo trước bản sửa cột `paid`, mục 3). Chủ dự án quyết: đo lại baseline bằng
   `python evals/run_evals.py --update-baseline`, và/hoặc nới dung sai riêng cho chỉ số chênh lệch theo nhóm (độ lệch
   chuẩn đo được 0,06) hay tăng số lần chia (5 → 20) để số đo ổn định hơn.
3. Đã làm 08/12/2026: chạy nhóm test PostgreSQL, migration `b3d71e5a9c20`, khôi phục trên schema hiện tại (AC-BM-12).
   Còn: đưa job PostgreSQL vào CI; cho test sao lưu tự dọn CSDL đích; chốt SLO tải trên máy chủ thí điểm.
4. Hiện quy tắc "G1 < 10" trên màn cảnh báo và thống nhất thang xếp loại giữa mô hình (6,99–8,49 là "Giỏi") và
   khoảng điểm gửi AI (7,0–8,5 là "Khá").
5. Chủ dự án nghiệm thu PR #1.
