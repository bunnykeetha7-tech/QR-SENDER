# Architecture

The Vite/React site serves both the public `/shop/{slug}` customer flow and the owner dashboard. FastAPI exposes REST endpoints and stores account/upload metadata in SQLAlchemy. Local development uses SQLite and a local storage directory. PostgreSQL can be selected with `DATABASE_URL`; the file storage adapter is intentionally a local filesystem path and can be replaced with an S3-compatible object store.

Customer files are streamed to random server-side names, associated with an upload record, and held in a durable pending queue. The receiver polls REST after connect/reconnect; WebSocket support is only an optional connection signal. The receiver writes to a `.part` temporary file, checks SHA-256, atomically renames, then acknowledges delivery. The QR code stays stable for the business unless revoked.

For public production deployment, put API and web behind HTTPS, set a long random `JWT_SECRET`, configure allowed CORS origins, persistent storage, database backups and retention cleanup. Hosting, bandwidth and storage may incur infrastructure costs; the application has no subscription or payment system.
