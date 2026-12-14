# QR Sender

**Scan. Attach. Send.** QR Sender is a free QR-based file intake system. Customers scan a shop QR code and upload from their phone browser without installing an app or creating an account. The shop owner uses a web dashboard and an optional Python desktop receiver.

## Quick start

Requires Python 3.12+ and Node.js 20+.

```powershell
# Backend (PowerShell)
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`, create an owner account and register your business. The permanent QR points to its `/upload/{slug}` page. API docs are at `http://localhost:8000/docs`.

## Desktop receiver

```powershell
cd desktop_receiver
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Create a receiver token by calling `POST /api/receiver/register` with the owner JWT and JSON `{"device_name":"Front counter PC"}`. Paste the returned `device_token` into the receiver and set its API URL to the deployed HTTPS API address (or set `QR_SENDER_API_URL`). It polls the durable pending queue, writes each item as a temporary file, verifies SHA-256, atomically renames it, and acknowledges receipt. If the shop computer is offline, the server retains queue items in its configured private storage until it reconnects. Notification support and background startup controls are planned; this initial receiver has tray minimize and manual/periodic polling.

## Local configuration

Copy `backend/.env.example` to `backend/.env`. Local defaults use SQLite and disk. Environment files, databases, and customer uploads are excluded from Git.

## Public cloud deployment

The Render Blueprint deploys the React site as a static site and FastAPI as a Python web service. File objects live in a private Cloudflare R2 bucket; PostgreSQL is external so the app does not rely on Render's expiring Free Postgres. See [deployment setup](docs/deployment.md) for required environment variables, VS Code tasks, automatic deployment, custom domains, and free-tier limits.

The source repository is [QR-SENDER on GitHub](https://github.com/bunnykeetha7-tech/QR-SENDER). GitHub Actions runs backend tests and the frontend build. Render is configured to deploy after those checks pass. Use the VS Code task `QR Sender: Deploy main to Render` after committing your changes.

Docker Compose is included as a development convenience. The backend is at `backend/app/main.py`, the React site at `frontend/src/main.jsx`, the receiver at `desktop_receiver/main.py`, and technical notes are in `docs/`.

## Current MVP limits

- Receiver polling is every five seconds; WebSocket is a connection stub and polling remains the reliable queue mechanism.
- Upload rate limiting is process-local; use Cloudflare rate-limit rules or a shared limiter before scaling the API across multiple instances. Malware scanning, automated retention cleanup, duplicate-submit idempotency, email verification, and password reset are not included.
- File types and size/count are validated; JPEG, PNG and PDF get basic signature checks. Office/media content needs deeper inspection for public production use.
- PyInstaller configuration is provided; Windows/macOS/Linux installers have not been built or tested. Package each platform on that platform.
- Automated API flow tests: install `backend/requirements-dev.txt`, then run `cd backend; python -m pytest`.

## License

MIT. See [LICENSE](LICENSE).

## Security and file previews

This isolated upgrade includes image/video/PDF previews, server-generated thumbnails, token revocation, CORS/security headers and upload validation. See [security audit](docs/security-audit.md) and [preview behavior](docs/file-preview.md). The security report lists checks not run and current dependency installation limits.
