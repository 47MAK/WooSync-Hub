import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from config import BASE_DIR, get_settings


def resolve_database_path(path: str | None = None) -> str:
    configured = path or get_settings().database_path
    if not Path(configured).is_absolute():
        configured = str(BASE_DIR / configured)
    return configured


def get_connection(database_path: str | None = None) -> sqlite3.Connection:
    path = resolve_database_path(database_path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database_connection(database_path: str | None = None):
    connection = get_connection(database_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path: str | None = None) -> None:
    with database_connection(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL UNIQUE,
                name TEXT,
                description TEXT,
                meta_description TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL DEFAULT 0,
                category TEXT,
                brand TEXT,
                tags TEXT,
                attributes TEXT,
                stock_quantity INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Draft',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS remote_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
                sku TEXT NOT NULL,
                name TEXT,
                description TEXT,
                price REAL,
                sync_mode TEXT NOT NULL,
                synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS sync_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
                sku TEXT,
                operation TEXT NOT NULL,
                sync_mode TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_products_status ON products(status);
            CREATE INDEX IF NOT EXISTS idx_sync_logs_created ON sync_logs(created_at);
            """
        )
        product_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(products)").fetchall()
        }
        if "meta_description" not in product_columns:
            connection.execute(
                "ALTER TABLE products ADD COLUMN meta_description TEXT NOT NULL DEFAULT ''"
            )


def to_json(value: Any) -> str:
    if value is None:
        return "[]"
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return "[]"
        try:
            parsed = json.loads(value)
            return json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            return json.dumps([item.strip() for item in value.split(",") if item.strip()], ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]
