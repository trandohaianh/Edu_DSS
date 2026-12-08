# EduDSS — Kiến trúc hệ thống

> **Trạng thái: BẢN NHÁP — chờ chủ dự án duyệt** (soạn 21/11/2026, dựa trên commit 6e9710d)
>
> Cập nhật 05/12/2026: mục 5.2 (production bật PostgreSQL cho cả 13 kho) và số migration (11, head `7b9e2c4f1a30`) đã
> đối chiếu lại với code. Cập nhật 07/12/2026: 12 migration, head `b3d71e5a9c20` (thêm bảng `lp_school_settings`).

Tài liệu này mô tả EduDSS **đang được xây như thế nào** trong code hiện tại. Không có thành phần nào được
bịa thêm. Mỗi ý đều ghi nguồn (đường dẫn trong repo, có số dòng khi cần). Lý do nào do người soạn tự suy ra
từ code thì ghi **(suy luận — cần xác nhận)**.

Tài liệu liên quan: [../requirements/PRD.md](../requirements/PRD.md) ·
[../database/SCHEMA.md](../database/SCHEMA.md) · [../ux/SCREEN_MAP.md](../ux/SCREEN_MAP.md) ·
[../operations/RELEASE_PROCESS.md](../operations/RELEASE_PROCESS.md) ·
[../operations/BACKUP_RECOVERY_RUNBOOK.md](../operations/BACKUP_RECOVERY_RUNBOOK.md)

---

## 1. Tóm tắt bằng lời thường

- EduDSS là **một ứng dụng web Streamlit duy nhất**. Không có backend API riêng, không có frontend riêng.
  Mọi màn hình, xử lý nghiệp vụ và học máy chạy chung trong một tiến trình Python
  (`Dockerfile:138`, `run_dss.py:1-5`).
- Cùng container còn chạy một tiến trình nhỏ trả lời kiểm tra sức khoẻ (`/livez`, `/readyz`) và số đo
  `/metrics` ở cổng 8081 (`dss/core/health_server.py:3-16`, `Dockerfile:138`).
- Dữ liệu có **hai chế độ lưu**: máy dev lưu ra file (JSON/CSV/joblib/SQLite) trong `data_warehouse/`.
  Bản production lưu vào **PostgreSQL 16 + pgvector**, bật **riêng cho từng tính năng** bằng biến
  `EDUDSS_<TÍNH_NĂNG>_STORE=postgres` (`dss/core/persistence_config.py:55-117`).
- Đi ra ngoài Internet: Caddy lo HTTPS. Bên trong có thể gọi AI ngoài (OpenAI, Gemini, Groq) hoặc AI chạy
  tại chỗ (Ollama), và kết nối LMS (Moodle, webhook LMS/CMS).

## 2. Sơ đồ tổng thể

```mermaid
flowchart LR
    U["Trình duyệt người dùng"] -->|"HTTPS 443"| C["Caddy - TLS, header bảo mật"]
    C -->|"HTTP + WebSocket 8501"| ST

    subgraph APP["Container app - một tiến trình Streamlit"]
        ST["run_dss.py -> dss/main.py"] --> TABS["Màn hình: dss/tabs/"]
        TABS --> SVC["Nghiệp vụ: dss/services/"]
        SVC --> CORE["Lõi và ML: dss/core/, dss/core/training/"]
        SVC --> PLAT["Nền tảng lớp học: dss/platform/"]
        SVC --> DBL["Truy cập CSDL: dss/db/"]
        CORE --> DBL
        HS["health_server: livez, readyz, metrics 8081"]
    end

    subgraph STORE["Lưu trữ"]
        PG[("PostgreSQL 16 + pgvector, RLS")]
        FS[("File cục bộ data_warehouse/: JSON, CSV, joblib, SQLite")]
    end

    DBL -->|"STORE=postgres"| PG
    PLAT -->|"PLATFORM_STORE=postgres"| PG
    CORE -->|"mặc định local"| FS
    PLAT -->|"local"| FS

    subgraph EXT["Dịch vụ bên ngoài, tuỳ chọn"]
        LLM["LLM: OpenAI, Gemini, Groq, Hugging Face"]
        OLL["Ollama chạy tại chỗ"]
        LMS["Moodle Web Services"]
        WH["Webhook LMS/CMS có ký HMAC"]
        GG["Google OIDC - st.login"]
        ENG["Learning engine qua EDUDSS_ENGINE_URL"]
    end

    SVC --> LLM
    SVC --> OLL
    SVC --> LMS
    WH --> SVC
    ST --> GG
    SVC --> ENG

    MON["monitoring/: luật cảnh báo, dashboard Grafana"] -.->|"đọc"| HS
```

Nguồn sơ đồ: luồng Internet → Caddy → app → postgres lấy từ `deploy/production/docker-compose.prod.yml:3-12`.
Đường kết nối giữa các thư mục `dss/*` lấy từ các lệnh `import` trong `dss/main.py:61-68` và các file nêu ở mục 3.

## 3. Các thành phần

| Thành phần | Công nghệ | Code | Vai trò |
|---|---|---|---|
| Điểm vào | Streamlit `1.54.0` (`requirements.txt:20`) | `run_dss.py`, `dss/main.py` (908 dòng) | Nạp `dss/main.py`, gắn mã theo dõi cho mỗi lượt chạy lại (`run_dss.py:17-30`), dựng điều hướng theo vai trò |
| Màn hình (UI) | Streamlit | `dss/tabs/` (21 file, ví dụ `dashboard.py`, `ai_advisor.py`, `classroom_tab.py`) | Từng tab giao diện; được `dss/main.py:61-68` import |
| Nghiệp vụ | Python | `dss/services/` (ví dụ `auth_service.py`, `rag_service.py`, `model_registry.py`, `llm_gateway.py`) | Đăng nhập, phân quyền, RAG, kho mô hình, gọi LLM, kế hoạch học tập |
| Lõi và học máy | scikit-learn `1.8.0`, LightGBM `4.6.0`, SHAP `0.51.0` (`requirements.txt:32-58`) | `dss/core/`, gói huấn luyện `dss/core/training/` | Kho dữ liệu file (`warehouse.py`), huấn luyện, chọn chế độ lưu (`persistence_config.py`), sức khoẻ, số đo |
| Truy cập CSDL | SQLAlchemy 2, Alembic, psycopg2, pgvector (`requirements.txt:122-130`) | `dss/db/session.py`, `dss/db/models.py`, `dss/db/repositories/`, `dss/db/migrations/versions/` | 41 bảng lõi, 12 migration (head `b3d71e5a9c20`). Chi tiết: [SCHEMA.md](../database/SCHEMA.md) |
| Nền tảng lớp học | SQLAlchemy (bộ model riêng `PlatformBase`) | `dss/platform/models.py`, `dss/platform/store.py` | 14 bảng `lp_*`: trường, lớp, bài đánh giá, ngưỡng mức nắm vững của trường, chương trình. Dev dùng SQLite `learning_platform.sqlite3` (`dss/platform/store.py:38-44`) |
| Bảo mật | Python chuẩn | `dss/security/` (`pseudonymization.py`, `login_throttle.py`, `log_redaction.py`, `upload_security.py`, `prompt_boundary.py`) | Bút danh hoá, chặn đăng nhập dò mật khẩu, che dữ liệu nhạy cảm trong log |
| Mật khẩu | PBKDF2-HMAC-SHA256, 600.000 vòng | `dss/services/auth_service.py:48-84` | Băm mật khẩu tài khoản nội bộ |
| Đăng nhập Google | OIDC native của Streamlit (`st.login`) + Authlib (`requirements.txt:96`) | `dss/services/google_signin.py:1,83`, `ops/write_streamlit_secrets.py:1-6` | Đăng nhập bằng Google; cấu hình `[auth]` ghi vào `.streamlit/secrets.toml` khi container khởi động |
| Gọi LLM | `openai 2.14.0`, `google-genai 2.19.0`, `groq 1.0.0` (`requirements.txt:91-93`) | `dss/services/llm_gateway.py:246-442` | Chọn nhà cung cấp (`gemini`, `groq`, `openai`, `huggingface`, `ollama`), có chuỗi dự phòng (`llm_gateway.py:500-607`) |
| Embedding | `sentence-transformers 5.6.0` (`requirements.txt:85`), mô hình `all-MiniLM-L6-v2`, 384 chiều | `dss/core/ai_retrieval.py:21,133`, `dss/db/models.py:43` | Biến văn bản thành vector cho RAG, chạy tại chỗ |
| Kho vector | `LocalVectorStore` (file) / `PgVectorStore` (pgvector) | `dss/services/vector_store.py:82,309,669-684` | Chọn Postgres khi `EDUDSS_RAG_STORE=postgres`, ngược lại dùng file |
| Kết nối LMS | REST Moodle; webhook có chữ ký HMAC-SHA256 | `dss/services/moodle_connector.py:1-12`, `dss/integrations/lms_cms_connector.py:252-253`, `dss/services/lms_live_sync.py:53` | Lấy điểm, danh sách lớp từ Moodle; nhận sự kiện LMS/CMS, khoá ký đọc từ `EDUDSS_LMS_WEBHOOK_SECRET` |
| Learning engine (tuỳ chọn) | HTTP, có khoá ký | `dss/services/engine_gateway.py:41-45` | Chỉ bật khi đặt `EDUDSS_ENGINE_URL` |
| Sức khoẻ và số đo | `http.server`, `prometheus-client 0.26.0` (`requirements.txt:99`) | `dss/core/health_server.py`, `dss/core/metrics_exporter.py` | `/livez`, `/readyz` (kiểm CSDL, schema head, khoá bút danh), `/metrics` có Bearer token |
| Giám sát | Cấu hình Prometheus/Grafana | `monitoring/alerts/edudss-rules.yml`, `monitoring/grafana/edudss-production.json` | Luật cảnh báo và dashboard. Không file compose nào trong repo khởi chạy Prometheus hay Grafana, nên phải có hệ thống giám sát bên ngoài (suy luận — cần xác nhận) |
| HTTPS | Caddy 2 | `deploy/production/Caddyfile`, `deploy/standalone/Caddyfile:1-15` | Tự xin chứng chỉ Let's Encrypt/ZeroSSL, thêm header bảo mật, chuyển tiếp WebSocket |
| Công việc định kỳ | Python | `ops/pipeline` (chạy qua service `worker`, `deploy/standalone/docker-compose.yml:54-58`) | KPI theo giờ, kiểm chất lượng dữ liệu, sao lưu và diễn tập khôi phục (`deploy/cloud/docker-compose.yml:5`) |
| Công cụ vận hành | Python | `ops/migration_check.py`, `ops/backup_recovery.py`, `ops/bootstrap_identity.py` | Kiểm tra migration, sao lưu/khôi phục, tạo tài khoản quản trị đầu tiên |

**Không tìm thấy** module gửi email/SMTP nào trong `dss/` (tìm `smtp|sendmail|email.mime`, không có kết quả).

## 4. Lý do chọn công nghệ

| Lựa chọn | Lý do | Nguồn |
|---|---|---|
| Streamlit, một tiến trình | Dựng giao diện dữ liệu và ML nhanh bằng Python thuần, không cần đội frontend riêng. Đồ án có quy mô nhỏ | (suy luận — cần xác nhận) |
| Gộp về một codebase `dss/` | Bản monolith cũ `app/5.py` bị xoá vì hai codebase song song buộc mỗi thay đổi phải sửa hai lần | `docker-compose.yml:89-92` |
| PostgreSQL + Row Level Security | Chỉ lọc `organization_id` trong code thì một lần quên lọc là lộ dữ liệu trường khác. RLS biến việc cô lập trường thành bảo đảm của CSDL | `dss/db/migrations/versions/cbae9b411ed5_row_level_security_tenant_isolation.py:7-15` |
| App kết nối bằng role không phải superuser | Superuser và chủ bảng bỏ qua RLS. Production tách role chủ (chạy migration) và role app | `cbae9b411ed5_…py:17-23`, `deploy/production/docker-compose.prod.yml:47-54,68` |
| pgvector trong cùng PostgreSQL | Không cần thêm một CSDL vector riêng; sao lưu chung một chỗ | (suy luận — cần xác nhận); runbook sao lưu có cột pgvector ở `docs/operations/BACKUP_RECOVERY_RUNBOOK.md:3-4` |
| Chuyển sang Postgres từng tính năng một | Đổi toàn bộ chỗ lưu (nhất là đăng nhập) một lần là thay đổi lớn và rủi ro; phải tương thích ngược trước | `dss/db/models.py:3-11`, `dss/core/persistence_config.py:1-21` |
| Bảng ánh xạ 1:1 với file JSON cũ | Để việc chuyển dữ liệu chỉ là sao chép, không phải thiết kế lại | `dss/db/models.py:9-11` |
| Có `organization_id` ngay từ đầu | Thêm cột trường vào schema đã chạy về sau rủi ro hơn nhiều | `dss/db/models.py:13-15` |
| PBKDF2 qua `hashlib` | Thư viện chuẩn, không cần thêm dependency; 600.000 vòng theo khuyến nghị OWASP | `dss/services/auth_service.py:8-9,48-51` |
| Google qua `st.login` | Dùng OIDC có sẵn của Streamlit thay vì tự viết luồng OAuth | `dss/services/google_signin.py:1`, `ops/write_streamlit_secrets.py:3` |
| Embedding `all-MiniLM-L6-v2` chạy tại chỗ | Nhẹ, mặc định cho RAG; không gửi văn bản ra ngoài để tạo vector | `dss/core/ai_retrieval.py:21,133`; ý "không gửi ra ngoài" là (suy luận — cần xác nhận) |
| Nhiều nhà cung cấp LLM, có Ollama | Có chuỗi dự phòng; có thể chạy "không AI bên ngoài" khi để trống khoá API | `dss/services/llm_gateway.py:500-607`, `deploy/production/docker-compose.prod.yml:87-91` |
| Caddy | HTTPS tự động, tự gia hạn chứng chỉ | `deploy/standalone/Caddyfile:3-6` |
| Mặc định coi là production khi thiếu `EDUDSS_ENV` | Chạy an toàn khi quên cấu hình (fail closed) | `dss/core/runtime_mode.py:6-10,49-54` |

## 5. Hai chế độ lưu dữ liệu

### 5.1 Dev và production khác nhau thế nào

| | Dev (máy cá nhân, demo) | Production (một trường thật) |
|---|---|---|
| Bật bằng | `EDUDSS_ENV=development` (`dss/core/runtime_mode.py:10`) | `EDUDSS_ENV=production` (`deploy/production/docker-compose.prod.yml:65`) |
| Nơi lưu chính | File trong `data_warehouse/` (gốc dữ liệu lấy từ `dss/core/data_root.py`) | PostgreSQL 16 + pgvector (`docker-compose.prod.yml:27-28`) cho các tính năng đã bật; phần còn lại vẫn là file trong volume `appdata:/app/data_warehouse` (`docker-compose.prod.yml:93-94`) |
| Tài khoản | `users.json` | Bảng `users` (`EDUDSS_IDENTITY_STORE=postgres`, `dss/services/auth_service.py`, `dss/core/persistence_config.py:80-91`) |
| Mô hình ML | File joblib/JSON | **Vẫn là file joblib/JSON.** Postgres chỉ giữ bản sao metadata khi bật `ML_PROVENANCE` (`dss/core/persistence_config.py:67-76`) |
| Lớp học `lp_*` | SQLite `learning_platform.sqlite3` (`dss/platform/store.py:38-44`) | Postgres; production **bắt buộc** (`dss/platform/store.py:29-30`) |
| Migration | Không cần (file) | `python -m alembic upgrade head` qua service `migrate` (`docker-compose.prod.yml:47-59`) |

### 5.2 Công tắc từng tính năng

Mỗi công tắc là biến `EDUDSS_<TÊN>_STORE`, chỉ nhận `local` (mặc định) hoặc `postgres`. Giá trị khác thì báo lỗi.
Tên chưa có repository Postgres thì từ chối chạy, không âm thầm quay về file
(`dss/core/persistence_config.py:44-46,98-117`).

| Tính năng (`<TÊN>`) | Nơi đọc công tắc | Bảng Postgres | Prod compose đặt `postgres`? (`docker-compose.prod.yml:79-93`) |
|---|---|---|---|
| `IDENTITY` | `dss/services/auth_service.py` qua `repository_for` (`persistence_config.py:80-95`) | `users` | ✅ dòng 79 |
| `LEARNING_PLANS` | `dss/services/learning_plan_history.py:43,164` (production bắt buộc, dòng 43-44) | `recommendations` | ✅ dòng 80 |
| `PLATFORM` | `dss/platform/store.py:26-30` (production bắt buộc) | 14 bảng `lp_*` | ✅ dòng 81 |
| `CMS` | `dss/services/cms_lecture_repository.py:127` | `cms_*` | ✅ dòng 82 |
| `RAG` | `dss/services/vector_store.py:676` | `rag_documents`, `rag_chunks` | ✅ dòng 83 |
| `ADMIN_AI_CONFIG` | `dss/services/admin_ai_config.py:38` | `admin_ai_config` | ✅ dòng 86 |
| `SUBSCRIPTION` | `dss/services/subscription_service.py:68` | `subscriptions` | ✅ dòng 87 |
| `ACADEMIC` | `dss/services/academic_persistence.py:20` | `students`, `courses`, `grades`… | ✅ dòng 88 |
| `ML_PROVENANCE` | `dss/services/ml_provenance.py:698`, `dss/services/model_registry.py:165` | `model_versions`, `model_metrics`, `dataset_provenance`, `feature_schema_provenance`, `drift_evaluations` | ✅ dòng 89 |
| `ACTIVITY` | `dss/core/warehouse.py:760` | `activity_logs` | ✅ dòng 90 |
| `AI_TOKEN_USAGE` | `dss/services/token_tracker.py:190` | `ai_token_usage` | ✅ dòng 91 |
| `PREDICTIONS` | `dss/core/warehouse.py:364` | `predictions` | ✅ dòng 92 |
| `CONSULTATIONS` | `dss/core/warehouse.py:412` | `consultations` | ✅ dòng 93 |

Từ Bước 9 (22/11/2026), production bật PostgreSQL cho **cả 13 kho**. Các biến ghi thẳng giá trị `postgres` trong
`environment:` của service `app` (`docker-compose.prod.yml:79-93`), nên không cần thêm vào `production.env`.
Dữ liệu cũ dạng tệp chuyển sang bằng `python -m ops.migrate_file_stores` (`docker-compose.prod.yml:84-85`).
Thiết kế: [STEP9_FILE_STORES_TO_POSTGRES.md](STEP9_FILE_STORES_TO_POSTGRES.md). Schema đi kèm: 11 migration Alembic,
head `7b9e2c4f1a30` (thêm cột cho dự đoán, tư vấn, token AI).

Những gì vẫn nằm ở tệp trong volume `appdata`:
- Tệp mô hình joblib và metadata JSON. `ML_PROVENANCE` chỉ thêm **bản sao** metadata vào PostgreSQL, không thay tệp
  (mục 5.1; `dss/core/persistence_config.py:67-76`).
- Bộ dữ liệu tải lên và 3 kho CMS dạng `cms/*.json`: xoá dữ liệu theo yêu cầu chưa phủ các kho này
  (`docs/security/SECURITY_CHECKLIST.md` §4).

Volume `appdata` được sao lưu hằng ngày cùng CSDL (`docs/operations/BACKUP_RECOVERY_RUNBOOK.md:8,158`).

Code chỉ tự chặn production thiếu PostgreSQL ở `PLATFORM` (`dss/platform/store.py:29-30`) và `LEARNING_PLANS`
(`dss/services/learning_plan_history.py:43-44`). 11 kho còn lại dựa vào cấu hình compose; chạy production bằng cách
khác (không qua compose này) mà quên đặt biến thì các kho đó âm thầm dùng tệp.

## 6. Các cách triển khai

| Cách | File | Dùng cho | Lưu trữ | HTTPS |
|---|---|---|---|---|
| Docker Compose ở gốc repo | `docker-compose.yml` | Phát triển và thử tích hợp. Service `streamlit-dss` cổng 8502 (`docker-compose.yml:93-98`); `postgres` chỉ chạy khi bật profile `db` hoặc `integration-ab` (`docker-compose.yml:23-26`); có bộ giả lập LMS/CMS (`docker-compose.yml:2-8`) | File; Postgres tuỳ chọn | Không, chỉ mở `127.0.0.1` |
| Độc lập | `deploy/standalone/` (`docker-compose.yml`, `Caddyfile`, `README.md`, `smoke.sh`) | Một dự án tự có Caddy riêng. Dữ liệu **mô phỏng** (`EDUDSS_ENV=development` + `EDUDSS_PUBLIC_DEMO=1`) (`deploy/standalone/docker-compose.yml:1-13`) | File | Caddy riêng |
| Demo đám mây | `deploy/cloud/` | Demo công khai trên VM miễn phí, dùng chung Caddy với dự án khác qua mạng `edge` (`deploy/cloud/docker-compose.yml:1-12`) | File | Caddy chung |
| Production một trường | `deploy/production/` (`docker-compose.prod.yml`, `Caddyfile`, `production.env.example`, `remote_deploy.sh`, `remote_backup.sh`) | Trường thật. Chạy đúng image đã build và ký (`EDUDSS_IMAGE=…@sha256:…`), server không tự build (`docker-compose.prod.yml:14-19`) | PostgreSQL + pgvector + RLS, cộng volume file | Caddy, cổng 80/443 |

Trong production: `postgres` không mở cổng ra máy chủ và nằm trên mạng `backend` nội bộ
(`docker-compose.prod.yml:36-40,124-126`). `migrate` chạy một lần với role chủ:
`ops.migration_check precheck` → `alembic upgrade head` → `ops.migration_check verify` (`docker-compose.prod.yml:47-59`).
`app` chỉ khởi động sau khi `migrate` xong (`docker-compose.prod.yml:96-97`). Caddy chỉ khởi động khi app khoẻ
(`docker-compose.prod.yml:121-122`). Quy trình phát hành chi tiết: `docs/operations/RELEASE_PROCESS.md`.

Trạng thái: compose production ghi `CONFIGURATION_IMPLEMENTED` (`docker-compose.prod.yml:21-22`). Quy trình phát
hành ghi **NOT_VERIFIED**, chưa có máy staging hay production (`docs/operations/RELEASE_PROCESS.md:128`).

## 7. Mâu thuẫn với tài liệu cũ

| Tài liệu cũ nói | Code hiện tại | Ghi chú |
|---|---|---|
| Không có RDBMS; `PgVectorStore` là stub, cả 4 hàm CRUD không chạy SQL thật (`reports/final_ui_functional_audit/FINAL_ARCHITECTURE_TRUTH.md:117-124,128-130`) | Có PostgreSQL, 55 bảng, 12 migration, RLS. `PgVectorStore.add_chunks` chạy SQL thật có `SET LOCAL app.organization_id` (`dss/services/vector_store.py:364-380`) | Đã thêm dòng cảnh báo lỗi thời vào đầu file đó |
| Tài khoản chỉ lưu `users.json` vì "chưa có CSDL SQL thật" (docstring cũ của `dss/services/auth_service.py`) | `repository_for("IDENTITY")` dùng bảng `users` khi bật Postgres | Đã sửa docstring trong đợt này |
| Schema "chưa chuyển app đang chạy sang dùng" (`dss/db/models.py:3-8`) | Nhiều tính năng đã đọc/ghi Postgres khi bật công tắc (mục 5.2) | Chưa sửa (ngoài phạm vi đợt này) |
| Docstring `dss/services/auth_service.py:27-28`: "KHÔNG phải SSO/OAuth thật" | Đã có đăng nhập Google OIDC (`dss/services/google_signin.py`) | Chưa sửa (ngoài phạm vi đợt này) |
| Alembic head ví dụ `9f3a1c7d2e46` (`docs/operations/RELEASE_PROCESS.md:17`) | Head thật là `b3d71e5a9c20`. Code đọc head trực tiếp từ đồ thị migration, không cố định (`dss/db/schema_contract.py:28-44`) | Chỉ ghi nhận, chưa sửa file đó |
| Runbook sao lưu: Alembic `797f72d1c666`, 27 bảng (`docs/operations/BACKUP_RECOVERY_RUNBOOK.md:8-9`) | 12 migration, head `b3d71e5a9c20`, 55 bảng | Chỉ ghi nhận |
| "9 revisions, RLS FORCE on 34 tables", đề xuất thêm RLS cho `rag_chunks` và `model_metrics` (báo cáo nghiệm thu nội bộ 09/2026 (không công khai)) | 10 revision; RLS trên 50 bảng; `rag_chunks` và `model_metrics` đã có RLS từ `cbae9b411ed5_…py:60-63` | Xem [SCHEMA.md](../database/SCHEMA.md) mục 5 |
| Thư mục Flask `web-app/` (`docs/planning/TODO.md:11-18`) | Không có thư mục này; UI là Streamlit trong `dss/` | Đã thêm dòng cảnh báo lỗi thời |
| File `1.1.1.py` (`docs/planning/TODO_progress.md:1,27`) | Không có file này; điểm vào là `run_dss.py` → `dss/main.py` | Đã thêm dòng cảnh báo lỗi thời |
