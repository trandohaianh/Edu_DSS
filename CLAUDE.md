# Edu_DSS — hướng dẫn cho trợ lý AI
Cập nhật 08/12/2026

EduDSS là ứng dụng web Streamlit (Python) hỗ trợ ra quyết định trong giáo dục: phát hiện sớm sinh viên có nguy cơ, dự đoán xếp loại và điểm kỳ sau bằng học máy có giải thích (SHAP), phân cụm sinh viên, trợ lý AI tư vấn có RAG trên bài giảng/quy chế. Người dùng là giảng viên/cố vấn học tập, sinh viên và quản trị viên của một trường. Dữ liệu đi kèm repo là **dữ liệu mô phỏng**. Phiên bản `1.0.0-rc.1` (tệp `VERSION`); đã qua các bước yêu cầu → kiến trúc → CSDL → UI/UX → bảo mật (bước 7) → kiểm thử hệ thống (bước 8) → triển khai, sao lưu (bước 9). Hiện đang ở giai đoạn bảo trì và hoàn thiện giao diện.

## Chính sách repo
- Remote `origin` = `github.com/trandohaianh/Edu_DSS`, **công khai** (portfolio). Mọi thứ commit đều có người ngoài đọc: viết như tài liệu kỹ thuật chuyên nghiệp.
- Push bình thường; **không force-push** (nhất là `main`). `main` phải luôn chạy được và qua CI.
- Không commit `.env`, khoá, `.streamlit/secrets.toml`, dữ liệu runtime (`data_warehouse/`, `uploads/`, `models/`), dữ liệu sinh viên thật, tài liệu cá nhân. `pre-commit` và `tools/secret_scan.py` chặn bí mật.
- Không đưa vào repo nội dung về dự án khác, kế hoạch kinh doanh hay thông tin cá nhân.
- Nhánh làm việc hiện tại: `fix/concurrency-limits` (đi trước `main` 42 commit, chưa merge; PR #1 đang mở).

## Kiến trúc
```
Trình duyệt ─HTTPS─▶ Caddy (deploy/*) ─HTTP+WebSocket 8501─▶ một tiến trình Streamlit
  run_dss.py → dss/main.py: đăng nhập, đồng ý xử lý dữ liệu, thanh trên, menu theo vai trò
    dss/tabs/ (giao diện) ─▶ dss/services/ (nghiệp vụ) ─▶ dss/core/ (ML, kho tệp) + dss/db/ (SQLAlchemy)
                                                        ├▶ PostgreSQL 16 + pgvector, RLS (production)
                                                        └▶ tệp JSON/CSV/joblib/SQLite trong data_warehouse/ (dev)
  dss/core/health_server.py, cổng 8081: /livez /readyz /metrics
  Ngoài (tuỳ chọn): LLM OpenAI/Gemini/Groq/Hugging Face, Ollama, Moodle, webhook LMS (HMAC), Google OIDC (st.login)
```
Thư mục → vai trò:
- `run_dss.py` — điểm vào; gắn che bí mật trong log, mã theo dõi mỗi lượt chạy lại; `EDUDSS_PROFILE_DIR` để đo cProfile.
- `dss/main.py` (963 dòng) — khung app: khởi động, đăng nhập, cổng đồng ý, thanh trên, điều hướng, gọi tab.
- `dss/config.py` — nơi duy nhất nạp `.env`; cờ thư viện tuỳ chọn `*_AVAILABLE`; chế độ sáng/tối.
- `dss/tabs/` (24 tệp) — mỗi trang một module: `ai_advisor` (Trợ lý AI, cấu hình AI), `eda` (khám phá dữ liệu), `ml_hub` (huấn luyện, dự đoán), `clustering` (phân cụm, gợi ý), `advisory` (tư vấn, hướng nghiệp), `dashboard`, `home`, `warehouse_tab` (kho dữ liệu, Model Registry), `knowledge_base` (tài liệu RAG, duyệt tài liệu), `learning_explainer_tab`, `lecturer_pages` (3 trang giảng viên), `classroom_tab` (lớp học; phần phản hồi sau bài làm và ngưỡng mức nắm vững ở `assessment_feedback_view`), `programs_tab`, `admin_settings` (cài đặt, người dùng, tích hợp LMS), `admin_reports`, `evaluation_report`, `engine_advisor`, `university_onboarding_tab`, `learning_plan_workspace`, `consultation_history`, `top_bar` (tài khoản, đăng xuất, công tắc sáng/tối), `loading_screen`, `ui_kit` (thành phần dùng chung, luôn escape HTML).
- `dss/services/` (85 tệp), theo nhóm:
  - Xác thực, quyền: `auth_service` (PBKDF2, `require_role`), `google_signin`, `lecturer_scope`, `tenant_service`, `user_management_service`, `privacy_notice`, `subscription_service` (gói thuê bao, quyền dùng của tổ chức).
  - ML: `model_service`, `model_registry`, `model_metrics`, `model_explainability` (SHAP), `ml_provenance`, `clustering_service`.
  - AI/LLM: `llm_gateway` (chọn nhà cung cấp, dự phòng, retry, giới hạn), `ai_router` (định tuyến 3 tầng), `agent`, `token_tracker`, `token_budget`, `context_builder`, `semantic_cache`, `circuit_breaker`, `output_guard`, `safety_classifier`, `prompt_security`, `privacy_service`, `ai_decision_audit`.
  - RAG, tài liệu: `rag_service`, `vector_store` (file / pgvector), `chunking_service`, `document_ingestion`, `document_governance`, `document_approval_service`, `citation_service`, `rag_namespaces`, `cms_*`, `rag_evaluator`, `llm_evaluator`.
  - Quy chế, tính điểm tất định: `rule_engine`, `gpa_calculator`, `regulation_resolver`, `regulation_store`, `validator`, `diagnosis_engine`.
  - Học tập, hướng nghiệp: `learning_explainer*`, `learning_plan*`, `learning_profile`, `career_*`, `diagnostic_assessment`, `resource_catalog`.
  - Lớp học, chương trình, LMS: `classroom_service`, `classroom_learning_service`, `assessment_feedback` (câu sai, chủ đề cần củng cố, lộ trình ôn tập; ngưỡng mức nắm vững của trường), `program_allocation_service`, `university_onboarding`, `lms_connector`, `moodle_connector`, `lms_live_sync`, `engine_gateway`.
  - Khác: `data_lifecycle` (xuất/xoá dữ liệu), `report_service`, `lecturer_reports`, `pdf_certificate_service`, `search_service`.
- `dss/core/` — `training/` (`classification`, `regression`, `preprocessing`, `common`; `trainers.py` chỉ re-export), `target_utils` (`filter_leakage_features`, alias mục tiêu), `feature_utils`, `data_helpers` (`generate_data` mô phỏng), `warehouse` (kho tệp: dataset, mô hình, dự đoán, tư vấn, hoạt động), `models` (lớp `MultiAIProvider`: gọi nhà cung cấp LLM, kiểm Ollama, đọc khoá API; tên tệp dễ hiểu nhầm; phần còn lại ghép qua mixin `ai_retrieval` (embedding, RAG), `ai_advice` (prompt tư vấn), `ai_knowledge_base` (tài liệu mẫu viết sẵn), cùng `ai_catalog` (tên model) và `ai_provider_errors` (nhận diện lỗi, thử lại 429) — `models` re-export đủ; test patch `GEMINI_AVAILABLE`/`genai`/`_check_ollama_running` trên `dss.core.models` nên `call_ai_provider` phải ở lại đây), `roles` (nhãn tab, `TAB_ACCESS`), `runtime_mode`, `persistence_config`, `data_root`, `compute_limits`, `file_lock`, `health_server`, `metrics_exporter`, `observability`, `logging_config`.
- `dss/db/` — `models.py` (41 bảng), `session.py`, `repositories/` (15 tệp), `migrations/versions/` (12 migration Alembic, head `b3d71e5a9c20`), `seed.py` (chỉ dev/test).
- `dss/platform/` — 14 bảng `lp_*` (trường, lớp, bài đánh giá, chương trình, ngưỡng mức nắm vững `lp_school_settings`); SQLite ở dev, bắt buộc PostgreSQL ở production.
- `dss/security/` — bút danh hoá, chặn dò mật khẩu, kiểm tệp tải lên, che log, ranh giới prompt, trung hoà công thức khi xuất Excel/CSV.
- `dss/integrations/` — webhook LMS/CMS ký HMAC, LMS/CMS trên PostgreSQL. `dss/styles/main.css` (2.025 dòng) — toàn bộ giao diện, kể cả chế độ tối và khổ điện thoại.
- Ngoài `dss/`: `tests/` (222 tệp `test_*.py`; con: `e2e/`, `load/`, `security/`, `offline/`, `cache/`…), `ops/` (sao lưu/khôi phục, kiểm migration, tạo admin đầu tiên, pipeline định kỳ), `tools/` (quét bí mật, khoá phụ thuộc, release gate, benchmark, chụp màn hình), `evals/` (đánh giá ML/RAG/an toàn AI có ngưỡng), `simulator/` (LMS/CMS giả lập), `monitoring/` (luật Prometheus, dashboard Grafana), `deploy/{standalone,cloud,production}`, `postgres-init/`, `docker/experimental/`, `reports/` (biên bản theo thời điểm), `ui_reference/` (mockup HTML), `dữ liệu/` (3 CSV mẫu), `static/fonts/` (Be Vietnam Pro, chạy offline).

Khái niệm cốt lõi:
- **Chế độ chạy:** `EDUDSS_ENV` = `development`/`test`/`production`; **thiếu biến = production**, fail closed (không tài khoản demo, không dữ liệu mô phỏng). `EDUDSS_MODE` = `DEMO_SYNTHETIC`/`REAL_LMS`/`LOCAL_OFFLINE`. `EDUDSS_PUBLIC_DEMO=1` tắt tài khoản demo.
- **Dữ liệu:** cột tiếng Việt không dấu (`diem_giua_ky`, `ty_le_diem_danh`, `xep_loai`, `diem_ky_sau`). Phân loại `xep_loai`, hồi quy `diem_ky_sau`.
- **Mô hình:** chọn theo F1-macro (PR-AUC khi lớp thiểu số quá ít); chia train/test trước mọi tiền xử lý; imputer/scaler/SMOTE fit trong fold; `filter_leakage_features` chạy trước mỗi lần huấn luyện. Vòng đời Candidate → Production → Archived, **chỉ Admin** đưa lên Production; tệp mô hình kiểm SHA-256, lưu joblib (cả ở production).
- **Vai trò:** `Giảng viên / CVHT`, `Sinh viên`, `Admin` (`dss/core/roles.py`). Tab chưa khai báo trong `TAB_ACCESS` thì không ai thấy; giảng viên chỉ thấy sinh viên lớp được gán.
- **Lưu trữ:** công tắc `EDUDSS_<TÊN>_STORE=local|postgres` cho 13 kho (`dss/core/persistence_config.py`, `repository_for`); `deploy/production/docker-compose.prod.yml` bật postgres cho cả 13. Mọi bảng dữ liệu trường có `organization_id` + RLS; app phải chạy bằng role không phải superuser.
- **AI:** mọi lời gọi LLM qua `llm_gateway` (hạn mức theo người, trần ngân sách mặc định 5 USD/tháng chặn thật, 60 yêu cầu/phút, `output_guard`); dữ liệu gửi đi đã bút danh hoá. Điểm, quy chế, cảnh báo học vụ tính bằng mã tất định, không giao cho LLM.
- **Phản hồi sau bài làm (trang Lớp học):** tính tất định, không dùng AI. Sinh viên thấy câu sai, chủ đề cần củng cố, lộ trình ôn tập (mốc kiểm tra lại sau 7 ngày, `REVIEW_AFTER_DAYS`). Đáp án đúng và giải thích chỉ mở khi đã dùng hết lượt, bài đã đóng hoặc lớp đã đóng. Ba mức Chưa đạt / Cần củng cố / Đã vững theo hai mốc Admin từng trường đặt (`lp_school_settings`, mặc định 6 và 8); mốc dưới cũng là cờ "Cần xem xét hỗ trợ" của giảng viên.
- **Tài nguyên:** `EDUDSS_N_JOBS` (mặc định min(2, số nhân)), `EDUDSS_MAX_CONCURRENT_TRAININGS` (mặc định 1), tệp tải lên tối đa 10 MB.

## Lệnh thường dùng (Windows)
Chuẩn bị (PowerShell):
```powershell
$env:PYTHONUTF8='1'; $env:TMP='D:\_t\tmp'; $env:TEMP='D:\_t\tmp'
$PY = 'D:/KLTN/code/.venv/Scripts/python.exe'      # venv dùng cho dự án này
```
- Chạy app: `& $PY -m streamlit run run_dss.py --server.port 8501` (cần `.env` chép từ `.env.example`, có `EDUDSS_ENV=development`). Khi đang sửa code thêm `--server.fileWatcherType auto --server.runOnSave true`.
- `CHAY.bat` (bấm đúp): tự tạo `.venv` trong repo, cài theo lock, chạy cổng 8501 — dành cho người ngoài. `run_app.bat`: cổng 8502, gọi `streamlit` trong PATH (cần kiểm: có thể không trúng venv dự án).
- Test một tệp: `& $PY -m pytest tests/test_<chủ_đề>.py -q -p no:cacheprovider --basetemp=D:/_t/pt/<tên>`
- Như CI (lâu, 10–30 phút, chỉ chạy khi cần): `& $PY -m pytest tests --ignore=tests/e2e --ignore=tests/load -q -rfE -p no:cacheprovider --basetemp=D:/_t/pt/ci`
- E2E Playwright (tự bật Streamlit bằng `sys.executable` ở cổng trống, dữ liệu tạm riêng): `& $PY -m pytest tests/e2e/<tệp>.py -q -p no:cacheprovider --basetemp=D:/_t/pt/e2e`
- Test cần PostgreSQL tự `skip` khi thiếu URL. Biến: `DATABASE_URL`, `DATABASE_APP_ROLE_URL`, `WORKSTREAM_{AB,C,D,ONBOARDING}_{OWNER,DATABASE}_URL`, `EDUDSS_PLATFORM_TEST_{APP,OWNER}_URL`. CSDL dev: `docker compose --profile db up -d` (cần `DB_PASSWORD`, `DB_APP_PASSWORD`).
- Lint đúng như CI (ruff **0.14.5**; không có trong venv, máy dev có bản rời `D:/_t/ruff145/bin/ruff.exe` — cần kiểm còn không):
  - `ruff format --check .`
  - `ruff check --output-format json .` → số cảnh báo **≤ 438** (`RUFF_BASELINE` trong `.github/workflows/lint-test.yml`; chỉ được giảm, hôm nay đúng 438)
  - `ruff check --select F821,F822,F823,E9 .` → phải bằng 0
  - `& $PY tools/secret_scan.py .`
- Typecheck: repo **chưa cấu hình** mypy/pyright; mức tối thiểu là ruff F821/E9 + chạy test liên quan.
- Migration: `& $PY -m alembic upgrade head`, rồi `& $PY -m ops.migration_check verify`.
- Đánh giá: `& $PY evals/run_evals.py --skip-ml` (vài giây) hoặc bản đầy đủ (3–5 phút).
- Docker: `docker build -t edudss:local .`; bản HTTPS độc lập ở `deploy/standalone/` (xem README ở đó).

## Quy tắc code
- Ranh giới: `tabs/` → `services/` → `core/`, `db/`. `core/` và `services/` không import `tabs/`. Hiện còn 17 module core/services import `streamlit` (session_state, cache) — không thêm mới.
- Mỗi module **≤ 800 dòng**; vượt thì tách theo chức năng, giữ đường import cũ bằng re-export (mẫu `dss/core/trainers.py`).
- Không `from x import *` trong mã mới (ngoại lệ cũ ghi ở `pyproject.toml`).
- Định danh tiếng Anh; chú thích, docstring tiếng Việt có dấu. Lớp `PascalCase`; hàm/biến `snake_case`; nội bộ tiền tố `_`; hằng `UPPER_SNAKE_CASE`; cờ `<TÊN>_AVAILABLE`; hàm bool `is_/has_/can_/should_`; hàm vẽ `render_*`; khoá `st.session_state` `snake_case`, có tiền tố tab khi dễ trùng.
- CSDL: bảng `snake_case` số nhiều; khoá ngoại `<bảng_số_ít>_id`; thời điểm `<sự_kiện>_at` (UTC); cờ `is_*`; `uq_<bảng>_<cột>`, `ix_<bảng>_<cột>`. Bảng dữ liệu trường phải có `organization_id` + RLS. Đổi schema luôn kèm migration mới; **không sửa migration đã phát hành**.
- Biến môi trường: tiền tố `EDUDSS_` (`DSS_` là tiền tố cũ); biến mới thêm vào `.env.example`. Bí mật không có giá trị mặc định trong mã; thiếu thì từ chối (fail closed).
- Đường dẫn ghi dữ liệu luôn qua `get_data_root()` (`dss/core/data_root.py`); kho mới cần cả bản tệp lẫn PostgreSQL qua `repository_for`; ghi JSON dùng `dss/core/file_lock.py`.
- Gọi LLM chỉ qua `llm_gateway` (kèm `check_quota_and_rate_limit`, `guard_stream`); không gọi SDK nhà cung cấp thẳng từ tab.
- Chèn dữ liệu/câu trả lời AI vào HTML phải `html.escape` (hoặc dùng `ui_kit`); xuất Excel/CSV qua `safe_for_spreadsheet`; tệp tải lên qua `dss/security/upload_security.py`.
- Giao diện: màu, kiểu chỉ ở `dss/styles/main.css`, tab chỉ trình bày; một phông Be Vietnam Pro; tiêu đề trang dạng danh từ; đổi nhãn tab theo vai trò ở `roles.py` (không đổi khoá `TAB_ACCESS`).
- API Streamlit phải chạy trên **cả** 1.52.2 (venv dev) và 1.54.0 (lock, CI, Docker); trước khi dùng tham số mới, kiểm `inspect.signature` trong venv dự án.
- Ruff: `line-length = 120`, `quote-style = "preserve"`, target py311. Định dạng hàng loạt là commit riêng.
- Commit: tiêu đề ≤ 72 ký tự, tiếng Việt, nói việc gì thay đổi; thân nói vì sao và cách kiểm. Nhánh `<loại>/<mô-tả>` (`feature/`, `fix/`, `docs/`, `refactor/`, `release/`, `chore/`).

## Cách làm việc
- Trao đổi và báo cáo bằng tiếng Việt dễ hiểu, ít thuật ngữ; nói rõ việc đang ở giai đoạn nào trong quy trình 10 bước: yêu cầu → kiến trúc → CSDL → UI/UX → dựng dự án → tính năng → bảo mật → kiểm thử → triển khai → bảo trì.
- Chưa rõ yêu cầu hoặc chưa được chủ dự án xác nhận thì chưa viết code. Hỏi trước khi đổi kiến trúc, xoá/ghi đè dữ liệu, đổi CSDL có rủi ro, dùng dịch vụ trả phí hoặc triển khai production.
- TDD: viết test trước, chạy thấy FAIL, rồi mới sửa code tới khi PASS. Xong chạy typecheck + lint. Việc giao diện: chạy app thật, chụp màn hình và tự kiểm (bố cục, chữ, trạng thái lỗi/rỗng).
- Báo cáo tách rõ: đã viết / đã chạy / test đạt / đã triển khai / chủ dự án đã nghiệm thu.
- Chỉ commit khi được yêu cầu; commit message tiếng Việt, ngắn, nói thay đổi gì. Không force-push. Không in token, mật khẩu, khoá ra màn hình hay vào file.
- Máy phát triển Windows: không ghi thêm gì vào ổ C. Phần mềm/model cài ở E:\ (Ollama: E:\Ollama), tệp tạm và script thử để ở D:\_t (đặt TMP/TEMP=D:\_t\tmp). Tránh gọi npm/npx trực tiếp (ghi log vào ổ C): gọi `node node_modules/...`, hoặc đặt npm_config_cache và npm_config_logs_dir về D:\_t.

## Bẫy đã biết
- **Sai Python:** dùng `D:/KLTN/code/.venv/Scripts/python.exe` (Python 3.12.4, Streamlit 1.52.2). Không dùng `E:/python.exe` (Streamlit 1.56, khác API — từng crash thật vì tham số chỉ có ở bản mới). CI/Docker là Python 3.11 + Streamlit 1.54.0.
- **Tiếng Việt khi test:** thiếu `PYTHONUTF8=1` thì AppTest ghi tệp cp1252 → lỗi ký tự.
- **Đường dẫn dài:** luôn `--basetemp=D:/_t/pt/<tên>` ngắn (giới hạn 260 ký tự của Windows); `TMP/TEMP=D:\_t\tmp`.
- **Test giao diện chạy tab thật:** test tab và `main.py` dựng bằng AppTest qua bộ khung trong `tests/fixtures/` (`ai_advisor_app.py` cho chat Tư vấn AI, `main_app_d.py` chạy cả `main.py` với đăng nhập giả, `tab_apps_c.py`, `ml_hub_app.py`); cộng tác viên (LLM Gateway, RAG, dự đoán) patch ở module dùng nó. Chỉ còn 11 test quét mã có chủ đích (lint tĩnh toàn repo, mỗi test ghi `# Giữ dạng đọc mã nguồn: <lý do>`); đừng thêm test tìm chuỗi trong mã. `main.py` cài bộ lọc bỏ emoji đầu nhãn cho cả tiến trình (`install_display_text_filter`): so nhãn hiển thị qua `strip_leading_decoration`, nếu không test đỏ tuỳ thứ tự chạy.
- **Monkeypatch bộ huấn luyện:** patch ở module con trong `dss/core/training/`, không patch ở `trainers.py`.
- **Cô lập dữ liệu test:** `tests/conftest.py` đặt `EDUDSS_DATA_ROOT` ra thư mục tạm, `EDUDSS_ENV=test`, và có guard phát hiện test ghi vào `data_warehouse/` thật. Không gỡ cơ chế này.
- **`.env` và `EDUDSS_SKIP_DOTENV`:** `dss/config.py` nạp `.env` ở gốc repo lúc import (không ghi đè biến có sẵn), trừ khi `EDUDSS_SKIP_DOTENV=1` (`_load_env_file`, trạng thái ở `_DOTENV_STATUS`). CI, `tests/conftest.py` (đặt trước mọi import `dss`), `evals/run_evals.py` và `tools/release_gate.py` đều đặt cờ này, nên test không bao giờ đọc khoá AI thật trong `.env`. Muốn app dùng `.env` thì đừng đặt cờ này trong shell.
- **App trống:** quên `EDUDSS_ENV=development` thì app chạy chế độ production: không tài khoản demo, không dữ liệu mô phỏng.
- **Không tự tải lại:** `.streamlit/config.toml` đặt `fileWatcherType = "none"` (vì chậm 7–8 giây mỗi thao tác); khởi động lại app sau khi sửa.
- **Giới hạn tải lên:** đổi thì đổi cả `STREAMLIT_SERVER_MAX_UPLOAD_SIZE` lẫn `EDUDSS_MAX_UPLOAD_MB`.
- **RLS:** bị bỏ qua nếu app kết nối bằng superuser/chủ bảng; hiện chỉ cảnh báo, chưa chặn lúc khởi động.
- **Nhiều tiến trình:** production chạy 3 bản app sau Caddy với cookie giữ phiên; phiên Streamlit nằm trong RAM một tiến trình; khoá tệp chỉ đúng trên một máy.
- **Huấn luyện:** một lượt cùng lúc (`training_slot`, hết chỗ ném `TrainingBusyError`).
- **xgboost** cài riêng: `pip install --no-deps xgboost==3.1.2`.
- **Pillow 12.3.0** còn lỗ hổng; muốn vá phải nâng Streamlit (1.54 chặn `pillow<13`) — chờ chủ dự án quyết.
- **Playwright** đã cài trình duyệt ở `%LOCALAPPDATA%\ms-playwright` (ổ C); cài thêm thì đặt `PLAYWRIGHT_BROWSERS_PATH` ra ổ khác.
- **Tài liệu lịch sử:** `docs/planning/*` và nhiều tệp `reports/` mô tả bố cục cũ (`app/`, `web-app/`, `1.1.1.py`) — không coi là đặc tả hiện hành.

## Việc đang dở / bước tiếp theo
- Nhánh `fix/concurrency-limits` (08/12/2026) có 42 commit chưa vào `main`, đang ở PR #1: giới hạn tài nguyên huấn luyện, `CHAY.bat`, compose chạy khi chưa có `.env`, baseline ruff 445, giao diện sinh động + tiêu đề dạng danh từ, thanh trên có tài khoản/đăng xuất/công tắc sáng-tối, nút "☰ Menu" trên điện thoại; cờ `EDUDSS_SKIP_DOTENV`, test SHAP + `ml_provenance`, sửa tài liệu lệch; test đọc mã nguồn đổi sang chạy tab thật, tách `dss/core/models.py`, baseline ruff 438; sửa 5 lỗi (chat Tư vấn AI chạy lại không dừng khi chưa có provider, chat Hướng nghiệp chưa nối với AI, nhãn "Chân dung các nhóm", chú thích "Từ file", cảnh báo giả "ML provenance"; câu hỏi đang gõ ở chat Tư vấn AI và trang Giải thích bài học nay cũng được khử PII trước khi gửi AI); trang Lớp học có phản hồi sau bài làm (commit `2477180`, migration `b3d71e5a9c20`). CI chạy khi push `main` hoặc có pull request; máy dev không có `gh`, xem CI ở tab Checks của PR #1. Còn: mô tả PR #1 chưa nhắc tính năng phản hồi sau bài làm; migration `b3d71e5a9c20` chưa chạy trên PostgreSQL thật; chủ dự án nghiệm thu rồi merge.
- Thử giao diện trên điện thoại thật: chưa làm (`docs/testing/STEP8_SYSTEM_TEST_REPORT.md` §5).
- Tách tiếp các tệp > 800 dòng (`reports/BO_KHUNG_DU_AN.md` §7, §13): `dss/tabs/ai_advisor.py` 1.947, `dss/tabs/eda.py` 1.493, `advisory.py` 1.152, `ml_hub.py` 1.142, `dss/core/warehouse.py` 1.140, `clustering.py` 1.124, `auth_service.py` 1.112… Bước đầu: bỏ `import *` trong tab (test của các tab nay chạy tab thật nên không vỡ giả khi tách).
- Giảm baseline ruff 438: import thừa, `zip(strict=)`, đợt UP006/UP045 (~1.200 chỗ) làm commit riêng.
- Chờ chủ dự án quyết: RPO/RTO để nghiệm thu; AC-ML-11/12 có chặn bàn giao không; nâng Streamlit để vá Pillow; luật sư duyệt `docs/legal/PRIVACY_NOTICE_DRAFT.md`.
- `docs/requirements/ACCEPTANCE_CRITERIA.md` (soạn 21/11) còn 13 tiêu chí "Chưa có bằng chứng"; một số có thể đã làm ở bước 8–9 (cần kiểm).
- Hướng "nếu làm tiếp" trong `docs/DECISIONS.md`: chặn khởi động khi kết nối bằng superuser (#6), báo cáo trước/sau khi duyệt mô hình (#3), chia train/test theo học kỳ (#4), tham số quy chế ra tệp cấu hình có phiên bản (#5), tắt chế độ tệp ở production (#8).
- Rủi ro còn mở (`docs/security/SECURITY_CHECKLIST.md` §4): xoá dữ liệu chưa phủ 3 kho `cms/*.json` và dataset tải lên; giới hạn 60 yêu cầu/phút tính chung, trong RAM; webhook LMS chưa chống phát lại; "So sánh AI" chưa qua `output_guard`.
- Hiệu năng: 50 phiên đăng nhập cùng lúc p95 76,6 giây (3 tiến trình, máy dev) — chưa đạt, chờ chốt ngưỡng và đo trên máy chủ thí điểm. Quy trình phát hành production: NOT_VERIFIED, chưa có máy staging/production.
- Tài liệu cần cập nhật: `ARCHITECTURE.md`, `SCHEMA.md`, `SCREEN_MAP.md` vẫn ghi "bản nháp chờ duyệt"; `SCREEN_MAP.md` chưa có phần phản hồi sau bài làm của trang Lớp học, và số dòng trỏ vào `classroom_tab.py` đã lệch (tệp nay 322 dòng). (Đã sửa 05/12/2026: `ARCHITECTURE.md` §5.2 và số migration, số tệp test trong README, `evals/README.md`, `demo/README.md`. Đã sửa 07/12/2026: `SCHEMA.md` và `ARCHITECTURE.md` theo migration 12, head `b3d71e5a9c20`, 55 bảng.)
- Lỗi đã biết: test hẹn giờ `tests/test_llm_service.py::test_compare_providers_runs_concurrently_within_cap` đỏ khi chạy riêng tệp đó trên máy dev (lần gọi đầu tốn ~1,5 giây vì nạp module, ngưỡng 1,4 giây); chạy cả bộ thì đạt.

## Tài liệu nên đọc
- `README.md` — tổng quan, cài đặt, biến môi trường quan trọng, giới hạn.
- `docs/DECISIONS.md` — 8 quyết định kỹ thuật: vấn đề, phương án, đánh đổi, hướng tiếp.
- `docs/CONVENTIONS.md` — quy ước đặt tên, CSDL, biến môi trường, nhánh, commit.
- `docs/TRANG_THAI_10_BUOC.md` — trạng thái 10 bước ngày 08/12/2026, việc còn thiếu, kết quả test/eval lần rà soát.
- `docs/architecture/ARCHITECTURE.md` — thành phần, hai chế độ lưu, các cách triển khai.
- `docs/architecture/STEP9_FILE_STORES_TO_POSTGRES.md` — đưa kho tệp vào PostgreSQL.
- `docs/database/SCHEMA.md` — 55 bảng, RLS, chuỗi migration.
- `docs/ux/SCREEN_MAP.md` — màn hình theo vai trò, design token.
- `docs/requirements/PRD.md`, `MVP_SCOPE.md`, `ACCEPTANCE_CRITERIA.md` — yêu cầu, phạm vi, tiêu chí nghiệm thu.
- `docs/security/SECURITY_CHECKLIST.md` — checklist bước 7, rủi ro còn tồn tại.
- `docs/testing/STEP8_SYSTEM_TEST_REPORT.md` — PostgreSQL thật, sao lưu/khôi phục, thử tải 50 phiên.
- `docs/operations/` — `BACKUP_RECOVERY_RUNBOOK.md`, `RELEASE_PROCESS.md`, `SCALING.md`, `STREAMLIT_RECOVERY.md`.
- `docs/ai/` — định tuyến 3 tầng (`AI_ROUTING_MATRIX.md`), agent, ngân sách token, nhật ký quyết định AI.
- `reports/BO_KHUNG_DU_AN.md` — bộ khung dự án, danh sách tệp lớn, việc còn lại.
- `evals/README.md` — bộ đánh giá và ngưỡng chặn. `.env.example` — toàn bộ biến môi trường có chú thích.
- `tests/conftest.py` — cơ chế cô lập dữ liệu test.
