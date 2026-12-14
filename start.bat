@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.12 or newer, then run start.bat again.
  pause
  exit /b 1
)
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found. Install Node.js 20 or newer, then run start.bat again.
  pause
  exit /b 1
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo Creating the backend virtual environment...
  python -m venv backend\.venv
  if errorlevel 1 goto :failed
)

if not exist "backend\.venv\Scripts\uvicorn.exe" (
  echo Installing backend dependencies. This may take a few minutes...
  backend\.venv\Scripts\python.exe -m pip install --upgrade pip
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  if errorlevel 1 goto :failed
)

if not exist "frontend\node_modules\vite\bin\vite.js" (
  echo Installing website dependencies. This may take a few minutes...
  pushd frontend
  call npm install
  if errorlevel 1 (
    popd
    goto :failed
  )
  popd
)

if not exist "backend\.env" copy "backend\.env.example" "backend\.env" >nul

start "QR Sender API" /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --reload"
echo Waiting for the QR Sender API health check...
for /L %%i in (1,1,30) do (
  backend\.venv\Scripts\python.exe -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=1)" >nul 2>nul
  if not errorlevel 1 goto :api_ready
  timeout /t 1 /nobreak >nul
)
echo The QR Sender API did not become ready on http://127.0.0.1:8000.
echo Check the QR Sender API window for missing dependencies or startup errors.
pause
exit /b 1

:api_ready
echo API is ready.
start "QR Sender Website" /D "%~dp0frontend" cmd /k "npm run dev"
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:5173"
echo QR Sender is starting. Keep the API and Website windows open while you use it.
exit /b 0

:failed
echo Setup did not complete. Check your internet connection and try again.
pause
exit /b 1
