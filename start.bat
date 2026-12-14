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
timeout /t 3 /nobreak >nul
start "QR Sender Website" /D "%~dp0frontend" cmd /k "npm run dev"
timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"
echo QR Sender is starting. Keep the API and Website windows open while you use it.
exit /b 0

:failed
echo Setup did not complete. Check your internet connection and try again.
pause
exit /b 1
