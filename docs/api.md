# API

FastAPI publishes an interactive OpenAPI reference at `/docs`. Owner routes accept `Authorization: Bearer <JWT>`. Register/login return a JWT. Public customer endpoints need no customer account. Receiver registration requires an owner JWT and returns a device token once; receiver routes use `Authorization: Bearer <device_token>`.

The app implements authentication, business profile and upload policy, QR, public upload, dashboard, upload history, receiver registration/connect/pending/download/acknowledge/heartbeat routes. Customer upload creation returns an opaque `upload_token`; send it as `X-Upload-Token` on every file upload and the completion request. The token is stored hashed and prevents other customers from attaching files to a guessed upload ID. `/api/receiver/pending` is durable polling; `/ws/receiver` is currently informational and is not required to discover pending files.
