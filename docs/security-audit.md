# QR Sender security audit and preview upgrade

**Audit date:** 14 Dec 2026  
**Scope:** isolated copy at `QR-Sender-Security-Preview`; localhost/TestClient requests and test accounts only. The original project directory was restored and left unchanged.

## Results by requested check

| Check | Result | Evidence / limitation |
|---|---|---|
| Authentication bypass | Pass for tested owner routes | Missing and tampered bearer credentials return 401. Owner JWTs now expire after two hours and logout revokes their `jti`. |
| Unauthorized file access | Pass for tested preview/download routes | Missing auth is rejected; a different business owner gets 404; receiver access is business-scoped. |
| Cross-business access | Pass for exercised routes | Tests check dashboard totals, preview, upload detail and receiver download isolation. |
| SQL injection | No injectable query found; probe rejected | Database reads/writes use SQLAlchemy bound parameters; a SQL-like public slug returned 404. This is a focused test, not a formal static scan. |
| XSS | Pass for reviewed React sinks | User strings render as React text; no `dangerouslySetInnerHTML` or `.innerHTML` use. Added a restrictive CSP. A full browser payload suite was not run. |
| CSRF | Reduced by design | Owner state changes require an Authorization bearer header; the app does not authenticate owners using cookies. CORS now allows only configured origins. Cross-origin browser behavior was checked with TestClient, not a real browser. |
| Path traversal | Pass for tested filenames | Both slash styles are stripped to a basename, storage uses random server names, and the desktop receiver independently constrains names to its chosen destination. |
| Malicious uploads | Partial | Invalid image signatures, an executable double extension, and a script disguised as PNG are rejected. Images are decoded/verified; DOCX/XLSX zip contents and expansion limits are checked. There is no antivirus engine; valid-looking malware/polyglots can still require scanning. |
| MIME spoofing | Pass for covered types | Upload MIME headers are ignored; MIME is selected from validated content. Image, PDF, Office, text, and video signatures/containers are checked. |
| Double extensions | Pass for tested dangerous suffixes | `run.exe.jpg` is rejected; unsupported active types such as SVG/HTML are not accepted. |
| Oversized uploads | Pass for configured limit | A 1 MiB test cap was applied and an upload above it returned 413. The production default remains configurable at 50 MiB. A reverse proxy should also enforce a body limit. |
| Weak tokens/session handling | Improved; receiver lifecycle partial | Owner token uses HS256 allow-list, random `jti`, two-hour expiry and logout revocation. Receiver secrets are random and stored hashed server-side; owner can revoke a receiver. Desktop no longer saves the receiver secret in its config file and requires HTTPS for non-local API hosts. |
| Insecure API endpoints | Tested private endpoints require auth | Added security headers, request header/query bounds, restricted CORS and production docs disablement. The public upload endpoints remain intentionally public and rate-limited. |
| Rate-limit bypass | Partial | Login/register/upload limits return 429; forged `X-Forwarded-For` does not change the test client key. Limiter state is in-process, so multiple workers/instances or distributed source IPs can bypass aggregate limits. Use a shared limiter such as Redis for deployment. |
| Information leakage | Partial | Storage paths are not returned; preview/download paths are business-authorized and errors are generic. No independent log/side-channel review was run. |
| Dependency vulnerabilities | Version constraints updated; scanner incomplete | Requirements now require patched FastAPI/PyJWT/Pillow floors; React/Vite lock resolves to React 19.3.1 and Vite 8.4.2. `npm audit --offline` completed against the lockfile and reported 0 vulnerabilities. `pip-audit` is not installed in this environment, so Python transitive packages were not mechanically audited. The frontend lockfile audit succeeded offline; `pip-audit` was unavailable. See dependency notes below. |

## Changes made

- Configured explicit CORS origins, security response headers, query/header limits, upload request-size guard, and per-IP in-process throttling.
- Added two-hour owner JWTs, `jti`-based logout revocation, dummy-hash verification for unknown login accounts, and receiver-token revocation.
- Added filename normalization, double-extension rejection, image decode verification, PDF signature/end-marker checks, DOC signature checks, Office ZIP integrity/expansion checks, UTF-8 text checks, and MP4/MOV/WebM signatures.
- Added owner-authenticated preview and thumbnail routes. Dashboard previews use authenticated blobs and sandboxed PDF/text frames. Video codec errors are explained in the UI.
- Added receiver previews: image thumbnails, zoom and keyboard next/previous; Qt multimedia controls for playback, seek, volume and full-screen; Qt PDF viewer when available. Unsupported video codecs report a clear message.
- Hardened receiver file writes with safe basenames, unique temporary files, checksum verification and HTTPS enforcement for remote servers. Receiver token is not persisted to its config file.

## Dependency findings and verification boundary

The project constraints now require `fastapi>=0.163.2`, `PyJWT>=2.15.1`, `Pillow>=13.0.0`, `vite>=8.4.2`, and `react/react-dom>=19.3.1`. The FastAPI floor addresses [GHSA-f56c-v883-vx8r](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r); the PyJWT floor includes fixes listed in the [PyJWT advisories](https://github.com/jpadilla/pyjwt/security/advisories); Pillow 13.0.0 includes fixes listed in the [Pillow 13.0.0 security notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html). The locked Vite version 8.4.2 is beyond the affected ranges in [GHSA-p4f5-76q4-ffq7](https://github.com/vitejs/vite/security/advisories/GHSA-p4f5-76q4-ffq7), and React 19.3.1 is the fixed version listed for the applicable [React Server Components advisory](https://github.com/react/react/security/advisories/GHSA-xqc2-xf4c-x3h3); this app is client-rendered and does not include React Server Components.

The audit host currently has older global packages (FastAPI 0.141.1, PyJWT 2.10.1, Pillow 12.0.0) and no `qrcode` package. The project requirements are pinned to patched floors, but those newer packages were not installed here. Network/package registry access was unavailable, so the test run used the host's global environment. Install the updated requirements into the project's virtual environment before running it outside localhost. The npm lock audit is the available result for JavaScript packages; no transitive-package clean bill of health is claimed for Python.

## Test results

`python -m compileall -q backend/app backend/tests desktop_receiver` succeeded. `python -m pytest -q backend/tests` passed **6 tests** covering the prior upload/receiver flow plus auth tampering/logout, cross-business access, SQL-like input, path traversal, double extensions, MIME mismatch, oversized upload, authenticated preview/thumbnail/download, pending-to-delivered status behavior across multiple files, CORS, security headers and rate limiting.

Not run: Vite production build, pip vulnerability scanner, PySide6 GUI/media playback, real-browser PDF rendering, mobile browsers, malware scanner, multi-worker rate-limit testing, or live phone-to-desktop transfer. Dependencies could not be fetched from the package registries in this environment.
