import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    ollama_base_url: str
    ollama_model: str
    woocommerce_store_url: str
    woocommerce_consumer_key: str
    woocommerce_consumer_secret: str
    database_path: str


def get_settings() -> Settings:
    return Settings(
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "phi3"),
        woocommerce_store_url=os.getenv("WOOCOMMERCE_STORE_URL", "").strip().rstrip("/"),
        woocommerce_consumer_key=os.getenv("WOOCOMMERCE_CONSUMER_KEY", "").strip(),
        woocommerce_consumer_secret=os.getenv("WOOCOMMERCE_CONSUMER_SECRET", "").strip(),
        database_path=os.getenv("DATABASE_PATH", str(BASE_DIR / "woosync.db")),
    )
