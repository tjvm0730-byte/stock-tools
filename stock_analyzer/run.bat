@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 종목분석기
echo ============================================
echo   종목분석기 실행 중... (창을 닫으면 종료됩니다)
echo   브라우저가 자동으로 열립니다: http://localhost:8503
echo ============================================
where python >nul 2>nul
if errorlevel 1 (
  echo [오류] Python이 설치되어 있지 않습니다. 설치및실행방법.md 를 참고해 Python 3.10 이상을 설치하세요.
  pause
  exit /b 1
)
python -c "import streamlit, plotly, pandas, requests, feedparser" >nul 2>nul
if errorlevel 1 (
  echo 필요한 패키지를 설치합니다 (처음 1회, 1~3분 소요)...
  python -m pip install -r requirements.txt
)
start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:8503"
python -m streamlit run app.py --server.port 8503 --server.headless true
pause
