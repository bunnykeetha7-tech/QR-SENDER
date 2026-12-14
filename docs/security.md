# Security notes

- Owner passwords use Argon2. Owner JWTs are short-lived (two hours), HS256-only, include a unique token ID, and can be revoked at logout. Production configuration requires a 32-character JWT secret.
- Receiver tokens are high entropy and only hashes are persisted. Owners can revoke a receiver. Desktop token entry is not persisted; use HTTPS for any non-local server.
- CORS is limited to the comma-separated `ALLOWED_ORIGINS`. Owner authentication uses an Authorization bearer header rather than cookies, avoiding ambient-cookie CSRF. The frontend keeps the owner token in tab-scoped session storage and has a restrictive content security policy.
- Private file preview, thumbnails, download, upload history and receiver queue are owner/receiver scoped. Files use random storage keys and are never served from a public storage path.
- Uploads enforce count, size, extension, signature/content checks, decompression limits, and double-extension rules. This is not antivirus scanning; no malware engine is bundled and polyglot files may require external scanning.
- Rate limits are per-process and client address; they are useful for local protection but are not shared between workers. Add a shared limiter and configure a proxy with request/body limits before public deployment.
- SQLite `create_all` is used for local development. Use PostgreSQL and migrations/backups for production. Configure retention cleanup; the retention setting does not yet run a cleanup worker.
- Development dependencies and security pins are in requirements/package lock. Run dependency audit tools with network access and update the lock before deployment. The local test host's globally installed FastAPI/PyJWT/Pillow versions were below the new requirements floors.
