@echo off
rem ============================================================
rem  EduDSS Streamlit - chay o may
rem  Bam dup file nay. Mo http://localhost:8501
rem  Lan dau: tu tao .venv, cai thu vien (vai phut) va tao .env tu .env.example
rem  (.env.example dat EDUDSS_ENV=development: co tai khoan demo admin/admin123, giangvien/gv123).
rem  Gioi han tai nguyen: EDUDSS_N_JOBS (mac dinh 2 nhan), EDUDSS_MAX_CONCURRENT_TRAININGS (mac dinh 1).
rem ============================================================
setlocal
cd /d "%~dp0"

netstat -ano | findstr /r /c:":8501 .*LISTENING" >nul && (
  echo [!] Cong 8501 dang bi chiem, co the app da chay roi. Mo http://localhost:8501
  start "" http://localhost:8501
  pause & exit /b 0
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Da tao .env tu .env.example, che do development.
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/2] Lan dau: tao .venv va cai thu vien, mat vai phut...
  python -m venv .venv || goto :loi
  ".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :loi
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -c requirements.lock.txt || goto :loi
  ".venv\Scripts\python.exe" -m pip install --no-deps xgboost==3.1.2 || goto :loi
)

echo [2/2] Khoi dong EduDSS, trinh duyet tu mo...
echo Dung: dong cua so nay hoac bam Ctrl+C.
".venv\Scripts\python.exe" -m streamlit run run_dss.py --server.port 8501
exit /b 0

:loi
echo [LOI] Buoc tren that bai, xem thong bao phia tren.
pause
exit /b 1
