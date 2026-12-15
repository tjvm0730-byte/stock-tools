@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 외국인·기관 수급 레이더

where python >nul 2>&1
if errorlevel 1 (
  echo.
  echo [오류] Python이 설치되어 있지 않거나 PATH에 등록되지 않았습니다.
  echo        설치및실행방법.md 파일의 1단계를 따라 Python을 설치해 주세요.
  echo        설치 시 "Add python.exe to PATH" 체크를 꼭 해 주세요.
  echo.
  pause
  exit /b 1
)

python -c "import streamlit, plotly, pandas, pyarrow, requests" >nul 2>&1
if errorlevel 1 (
  echo.
  echo 처음 실행입니다. 필요한 패키지를 설치합니다. (1~3분, 한 번만)
  echo.
  python -m pip install --upgrade pip >nul 2>&1
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo [오류] 패키지 설치에 실패했습니다. 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
    pause
    exit /b 1
  )
)

echo.
echo ================================================================
echo   외국인·기관 수급 레이더를 시작합니다.
echo   잠시 후 브라우저가 자동으로 열립니다. (주소: http://localhost:8502)
echo   브라우저가 열리지 않으면 위 주소를 직접 입력하세요.
echo   프로그램을 끝내려면 이 창을 닫으세요.
echo ================================================================
echo.
start "" /b cmd /c "timeout /t 4 >nul & start "" http://localhost:8502"
python -m streamlit run app.py --server.port 8502 --server.headless true --browser.gatherUsageStats false
pause
