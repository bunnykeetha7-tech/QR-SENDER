# Installation

## Local development

1. Backend: `cd backend`, create a virtual environment, `pip install -r requirements.txt`, copy `.env.example` to `.env`, then `uvicorn app.main:app --reload`.
2. Frontend: `cd frontend`, run `npm install`, then `npm run dev`. Open `http://localhost:5173`; interactive API docs are at `http://localhost:8000/docs`.
3. Desktop receiver: install `desktop_receiver/requirements.txt`, run `python desktop_receiver/main.py`. In the owner dashboard, mint a receiver device token (see receiver registration endpoint/API docs), paste it into the receiver, and choose a destination folder.

## Packaging

The PyInstaller spec is a shared Python/PySide6 application build recipe. Build it on each target OS using a Python environment for that OS: Windows produces an EXE directory; macOS app/DMG and Linux AppImage/DEB wrapping are not yet configured or tested. No platform package is claimed as built or tested.
