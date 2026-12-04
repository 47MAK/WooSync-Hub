import csv
import json
import sqlite3
from datetime import datetime
from io import StringIO
from typing import Iterable

from database import database_connection, initialize_database, rows_to_dicts, to_json


DRAFT = "Draft"
NEEDS_REVIEW = "Needs Review"
READY_TO_PUBLISH = "Ready to Publish"
PUBLISHED = "Published"
SYNC_FAILED = "Sync Failed"
VALID_STATUSES = (DRAFT, NEEDS_REVIEW, READY_TO_PUBLISH, PUBLISHED, SYNC_FAILED)


def create_product(data: dict, database_path: str | None = None) -> int:
    sku = str(data.get("sku", "")).strip()
    if not sku:
        raise ValueError("SKU is required.")
    with database_connection(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO products
            (sku, name, description, meta_description, price, category, brand, tags, attributes,
             stock_quantity, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sku,
                str(data.get("name", "")).strip(),
                str(data.get("description", "")).strip(),
                str(data.get("meta_description", "")).strip(),
                float(data.get("price", 0) or 0),
                str(data.get("category", "")).strip(),
                str(data.get("brand", "")).strip(),
                to_json(data.get("tags")),
                to_json(data.get("attributes")),
                int(data.get("stock_quantity", 0) or 0),
                data.get("status", DRAFT),
            ),
        )
        return cursor.lastrowid


def update_product(product_id: int, data: dict, database_path: str | None = None) -> None:
    sku = str(data.get("sku", "")).strip()
    if not sku:
        raise ValueError("SKU is required.")
    with database_connection(database_path) as connection:
        connection.execute(
            """
            UPDATE products SET
              sku=?, name=?, description=?, meta_description=?, price=?, category=?, brand=?,
              tags=?, attributes=?, stock_quantity=?, status=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (
                sku,
                str(data.get("name", "")).strip(),
                str(data.get("description", "")).strip(),
                str(data.get("meta_description", "")).strip(),
                float(data.get("price", 0) or 0),
                str(data.get("category", "")).strip(),
                str(data.get("brand", "")).strip(),
                to_json(data.get("tags")),
                to_json(data.get("attributes")),
                int(data.get("stock_quantity", 0) or 0),
                data.get("status", DRAFT),
                product_id,
            ),
        )


def delete_product(product_id: int, database_path: str | None = None) -> None:
    with database_connection(database_path) as connection:
        connection.execute("DELETE FROM products WHERE id=?", (product_id,))


def get_product(product_id: int, database_path: str | None = None) -> dict | None:
    with database_connection(database_path) as connection:
        row = connection.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    return dict(row) if row else None


def list_products(database_path: str | None = None, search: str = "", status: str = "") -> list[dict]:
    query = "SELECT * FROM products WHERE 1=1"
    params = []
    if search:
        query += " AND (name LIKE ? OR sku LIKE ? OR category LIKE ? OR brand LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term, term])
    if status:
        query += " AND status=?"
        params.append(status)
    query += " ORDER BY updated_at DESC, id DESC"
    with database_connection(database_path) as connection:
        rows = connection.execute(query, params).fetchall()
    return rows_to_dicts(rows)


def validate_product(product: dict, database_path: str | None = None) -> dict:
    errors = []
    warnings = []
    if not str(product.get("name", "")).strip():
        errors.append("Product name is missing.")
    sku = str(product.get("sku", "")).strip()
    if not sku:
        errors.append("SKU is missing.")
    try:
        price = float(product.get("price", 0) or 0)
        if price < 0:
            errors.append("Price cannot be negative.")
    except (TypeError, ValueError):
        errors.append("Price must be a valid number.")
    if not str(product.get("description", "")).strip():
        errors.append("Description is missing.")
    if not str(product.get("category", "")).strip():
        errors.append("Category is missing.")
    try:
        stock = int(product.get("stock_quantity", 0) or 0)
        if stock < 0:
            errors.append("Stock quantity cannot be negative.")
    except (TypeError, ValueError):
        errors.append("Stock quantity must be a valid integer.")
    if not str(product.get("brand", "")).strip():
        warnings.append("Brand is not specified.")

    if sku:
        with database_connection(database_path) as connection:
            product_id = product.get("id")
            row = connection.execute(
                "SELECT id FROM products WHERE upper(sku)=upper(?) AND (? IS NULL OR id<>?)",
                (sku, product_id, product_id),
            ).fetchone()
        if row:
            errors.append("SKU already exists.")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


def transition_status(product_id: int, new_status: str, database_path: str | None = None) -> None:
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid product status: {new_status}")
    with database_connection(database_path) as connection:
        product = connection.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if not product:
            raise LookupError("Product not found.")
        if new_status in (READY_TO_PUBLISH, PUBLISHED):
            result = validate_product(dict(product), database_path)
            if not result["valid"]:
                raise ValueError("Cannot publish: " + " ".join(result["errors"]))
        connection.execute(
            "UPDATE products SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (new_status, product_id),
        )


def approve_for_publishing(product_id: int, database_path: str | None = None) -> None:
    transition_status(product_id, READY_TO_PUBLISH, database_path)


def import_products_csv(csv_text: str, database_path: str | None = None) -> dict:
    reader = csv.DictReader(StringIO(csv_text))
    imported = 0
    skipped = 0
    errors = []
    for row_number, row in enumerate(reader, start=2):
        try:
            create_product(row, database_path)
            imported += 1
        except sqlite3.IntegrityError:
            skipped += 1
            errors.append(f"Row {row_number}: duplicate SKU '{row.get('sku', '')}'.")
        except (ValueError, TypeError) as exc:
            skipped += 1
            errors.append(f"Row {row_number}: {exc}")
    return {"imported": imported, "skipped": skipped, "errors": errors}


def export_products_csv(database_path: str | None = None) -> str:
    products = list_products(database_path)
    fieldnames = [
        "sku", "name", "description", "meta_description", "price", "category", "brand",
        "tags", "attributes", "stock_quantity", "status",
    ]
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for product in products:
        row = {key: product.get(key, "") for key in fieldnames}
        for key in ("tags", "attributes"):
            try:
                value = json.loads(str(row[key])) if row[key] else []
                row[key] = ", ".join(value) if isinstance(value, list) else json.dumps(value)
            except json.JSONDecodeError:
                pass
        writer.writerow(row)
    return output.getvalue()


def create_sync_log(product_id: int, sku: str, operation: str, sync_mode: str,
                    status: str, message: str = "", database_path: str | None = None) -> int:
    with database_connection(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO sync_logs
            (product_id, sku, operation, sync_mode, status, message)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product_id, sku, operation, sync_mode, status, message),
        )
        return cursor.lastrowid


def synchronize_demo(product: dict, database_path: str | None = None) -> dict:
    validation = validate_product(product, database_path)
    if not validation["valid"]:
        result = {"success": False, "message": "Validation failed: " + "; ".join(validation["errors"])}
    else:
        with database_connection(database_path) as connection:
            connection.execute(
                """
                INSERT INTO remote_products
                (product_id, sku, name, description, price, sync_mode)
                VALUES (?, ?, ?, ?, ?, 'Demo')
                """,
                (
                    product["id"], product["sku"], product.get("name"),
                    product.get("description"), float(product.get("price", 0) or 0),
                ),
            )
        result = {"success": True, "message": "Demo synchronization completed locally; no external store was contacted."}

    status = "Success" if result["success"] else "Failed"
    product_status = PUBLISHED if result["success"] else SYNC_FAILED
    with database_connection(database_path) as connection:
        connection.execute(
            "UPDATE products SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (product_status, product["id"]),
        )
    create_sync_log(
        product["id"], product["sku"], "Create/Update Demo",
        "Demo", status, result["message"], database_path,
    )
    return result


def synchronize_live(product: dict, database_path: str | None = None) -> dict:
    from integrations.woocommerce_client import (
        WooCommerceAPIError,
        WooCommerceConfigurationError,
        create_product,
        match_product_by_sku,
        update_product,
    )

    validation = validate_product(product, database_path)
    if not validation["valid"]:
        result = {"success": False, "message": "Validation failed: " + "; ".join(validation["errors"])}
    else:
        try:
            existing = match_product_by_sku(product["sku"])
            if existing:
                api_result = update_product(existing["id"], product)
                operation = "Update Live"
            else:
                api_result = create_product(product)
                operation = "Create Live"
            remote = api_result["data"]
            with database_connection(database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO remote_products
                    (product_id, sku, name, description, price, sync_mode)
                    VALUES (?, ?, ?, ?, ?, 'Live')
                    """,
                    (
                        product["id"], product["sku"], product.get("name"),
                        product.get("description"), float(product.get("price", 0) or 0),
                    ),
                )
            result = {"success": True, "message": f"Live synchronization succeeded (remote ID: {remote.get('id', 'unknown')})."}
        except (WooCommerceConfigurationError, WooCommerceAPIError) as exc:
            operation = "Create/Update Live"
            result = {"success": False, "message": str(exc)}
        except Exception as exc:
            operation = "Create/Update Live"
            result = {"success": False, "message": f"Unexpected live synchronization error: {exc}"}

    status = "Success" if result["success"] else "Failed"
    product_status = PUBLISHED if result["success"] else SYNC_FAILED
    with database_connection(database_path) as connection:
        connection.execute(
            "UPDATE products SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (product_status, product["id"]),
        )
    create_sync_log(
        product["id"], product["sku"], operation if 'operation' in locals() else "Create/Update Live",
        "Live", status, result["message"], database_path,
    )
    return result


def get_dashboard_stats(database_path: str | None = None) -> dict:
    with database_connection(database_path) as connection:
        counts = connection.execute(
            """
            SELECT
              COUNT(*) AS total,
              SUM(CASE WHEN status='Ready to Publish' THEN 1 ELSE 0 END) AS ready,
              SUM(CASE WHEN status='Needs Review' THEN 1 ELSE 0 END) AS review,
              SUM(CASE WHEN status='Published' THEN 1 ELSE 0 END) AS published,
              SUM(CASE WHEN status='Sync Failed' THEN 1 ELSE 0 END) AS failed
            FROM products
            """
        ).fetchone()
    return dict(counts)


def list_sync_logs(database_path: str | None = None, limit: int = 100) -> list[dict]:
    with database_connection(database_path) as connection:
        rows = connection.execute(
            "SELECT * FROM sync_logs ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return rows_to_dicts(rows)
