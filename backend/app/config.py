from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator

class Settings(BaseSettings):
    database_url: str = "sqlite:///./qr_sender.db"
    jwt_secret: str = "dev-only-change-me"
    environment: str = "development"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_base_url: str = "http://localhost:5173"
    storage_provider: str = "local"
    r2_account_id: str = ""
    r2_bucket_name: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    storage_dir: str = "./storage"
    max_file_mb: int = 50
    max_files: int = 10
    retention_days: int = 30
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def secure_production_defaults(self):
        if self.environment.lower() == "production" and (len(self.jwt_secret) < 32 or self.jwt_secret == "dev-only-change-me" or "replace-with" in self.jwt_secret.lower()):
            raise ValueError("Production requires a JWT_SECRET of at least 32 characters")
        if self.max_file_mb < 1 or self.max_files < 1 or self.max_files > 100:
            raise ValueError("Upload limits must be positive and MAX_FILES must be at most 100")
        if self.environment.lower() == "production":
            if not self.public_base_url.startswith("https://"):
                raise ValueError("Production PUBLIC_BASE_URL must be the public HTTPS frontend URL")
            if self.storage_provider.lower() != "r2":
                raise ValueError("Production requires private R2 object storage")
            if not all((self.r2_account_id, self.r2_bucket_name, self.r2_access_key_id, self.r2_secret_access_key)):
                raise ValueError("Production requires R2 account, bucket, access key, and secret key")
        return self

    @property
    def cors_origins(self):
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

settings = Settings()
