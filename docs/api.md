# API

FastAPI publishes an interactive OpenAPI reference at `/docs`. Owner routes accept `Authorization: Bearer <JWT>`. Register/login return a JWT. Public customer endpoints need no customer account. Receiver registration requires an owner JWT and returns a device token once; receiver routes use `Authorization: Bearer <device_token>`.

The app implements the authentication, business, QR, public upload, dashboard, upload history, receiver register/connect/pending/download/acknowledge/heartbeat routes named in the project brief. `/api/receiver/pending` is durable polling; the optional `/ws/receiver` endpoint is not required to discover pending files.
