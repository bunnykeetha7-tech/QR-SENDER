# Testing report

Run on the development host on 14 Dec 2026.

## Completed

- Python syntax compilation succeeded for backend, tests and desktop receiver.
- `python -m pytest -q backend/tests`: **6 passed**. Coverage includes auth/logout, tenant isolation, public upload, receiver download/acknowledgement, multi-file delivery status, owner download access while pending, traversal and double-extension handling, MIME mismatch, size limits, preview/thumbnail authorization, CORS, response headers and request throttling.
- `npm run build`: succeeded with Vite 8.4.2.
- `npm audit --offline`: **0 vulnerabilities** reported for the locked JavaScript dependency tree.

## Not run

- `pip-audit`: not installed; Python dependency advisory check is incomplete. The test host used older globally installed FastAPI/PyJWT/Pillow versions than the new project requirements.
- QR image/PDF generation: `qrcode` package is unavailable in the test environment.
- PySide6 receiver build/run, media playback, and Qt PDF preview were not tested.
- Real-browser PDF rendering, iPhone/Android behavior, malware scanning, multi-worker throttling, OS installers, and live phone-to-desktop delivery were not tested.

The local tests do not establish production readiness. Install the new dependency constraints and repeat the unrun checks before deploying publicly.
