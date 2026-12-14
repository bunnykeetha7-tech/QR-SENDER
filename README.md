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

Open `http://localhost:5173`, create an owner account and register your business. The permanent QR points to its `/shop/{slug}` page. API docs are at `http://localhost:8000/docs`.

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

The prepared production architecture uses Vercel for the React website, Render for FastAPI and PostgreSQL, and private Cloudflare R2 for uploaded objects. Render runs Alembic migrations before deploy; the API binds to `0.0.0.0:$PORT`. The desktop receiver connects outbound to the hosted API and does not expose a port on the shop computer.

Wait until you provide/purchase the real domain; this project intentionally does not choose one. Set the Vercel project root to `frontend`, build command to `npm run build`, output directory to `dist`, and `VITE_API_URL` to the HTTPS `api` hostname. In Render, set `PUBLIC_BASE_URL` to the root HTTPS website address and `ALLOWED_ORIGINS` to the website origin. Add the root domain to Vercel and the API hostname to the Render web service, then apply the DNS records provided by both services in Cloudflare. New QR codes use stable `/upload/{business-slug}` URLs. Existing `/shop/{slug}` routes remain accepted.

Create an R2 bucket with public access disabled and an API token scoped to that bucket. Add its account ID, bucket name, access key ID, and secret to Render's environment settings. Never place these provider credentials in GitHub, source files, or frontend variables. The Render Blueprint selects paid always-on compute and PostgreSQL plans; review current charges before creating resources. R2 billing depends on current storage and request usage.

For GitHub, sign in using the VS Code Accounts menu or GitHub Pull Requests extension and authorize this repository. Open this folder in VS Code, use Source Control to publish the `main` branch to `bunnykeetha7-tech/QR-SENDER`, then verify the Actions workflow passes. Never put a personal access token in a remote URL or commit it. The GitHub repository is currently empty, so this project copy will initialize its first `main` branch.

Deployment files: `render.yaml`, `frontend/vercel.json`, `.github/workflows/ci.yml`, and `backend/migrations/`. Source: [QR-SENDER on GitHub](https://github.com/bunnykeetha7-tech/QR-SENDER).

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
