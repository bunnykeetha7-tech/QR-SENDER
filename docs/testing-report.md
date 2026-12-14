# Testing report

Run on the development host on 14 Dec 2026 against the local project checkout. No live backend or Cloudflare bucket was available.

## Completed

- Python syntax compilation succeeded for backend, tests and desktop receiver.
- `python -m pytest -q backend/tests`: **8 passed** after account security and upload policy changes. Coverage includes auth/logout/password changes, tenant isolation, upload-session capability tokens, receiver registration/download/acknowledgement, QR revoke/reactivation, per-business limits and file types, multi-file delivery status, owner download access while pending, traversal/double-extension handling, MIME mismatch, size limits, preview/thumbnail authorization, CORS, response headers and request throttling.
- `npm run build`: succeeded with Vite 8.4.2 after the upload policy, receiver onboarding, and account/QR controls changes.
- Python syntax compilation succeeded for backend application, tests and desktop receiver.
- `python -m alembic upgrade head` succeeded against a fresh temporary SQLite database, including the upload-policy and upload-session migrations.
- `npm audit --offline --audit-level=moderate`: **0 vulnerabilities** reported from the local lockfile cache. This is not a current online advisory check.
- `render.yaml` parsed as YAML; `frontend/vercel.json` and `.vscode/tasks.json` parsed as JSON; `git -c core.whitespace=cr-at-eol diff --check` found no whitespace errors.

## Not run

- `pip-audit`: not installed; Python dependency advisory check is incomplete. The test host used older globally installed FastAPI 0.141.1, PyJWT 2.10.1, and Pillow 12.0.0 than the requirements specify.
- Backend QR PNG/PDF download routes: Python `qrcode` package is unavailable in the test environment. The frontend QR dependency successfully encoded a public upload URL as PNG, but physical scanning was not tested.
- PySide6 receiver build/run, media playback, and Qt PDF preview were not tested.
- Real-browser PDF rendering, iPhone/Android behavior, malware scanning, multi-worker throttling, OS installers, live phone-to-desktop delivery, Neon connectivity, and Cloudflare R2 upload/download were not tested.

The local tests do not establish production readiness. Install the requirements into the project environment and repeat the unrun checks after Neon/R2 credentials are configured. The Render free service sleeps after inactivity; the Free Render database is not selected because it expires after 30 days.
