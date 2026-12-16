import os
from functools import lru_cache
from pathlib import Path


class Settings:
    def __init__(self) -> None:
        self.database_url = os.environ.get(
            "XPLORE_DATABASE_URL", "postgresql+asyncpg://xplore:xplore@localhost:5432/xplore"
        )
        secret = os.environ.get("XPLORE_JWT_SECRET")
        if not secret or len(secret) < 32:
            raise RuntimeError("Set XPLORE_JWT_SECRET to a random string of 32+ characters")
        self.jwt_secret = secret
        default_data = Path(__file__).resolve().parents[3] / "data"
        self.data_dir = Path(os.environ.get("XPLORE_DATA_DIR", default_data))
        self.cors_origins = os.environ.get("XPLORE_CORS_ORIGINS", "http://localhost:5173").split(
            ","
        )


@lru_cache
def settings() -> Settings:
    return Settings()
