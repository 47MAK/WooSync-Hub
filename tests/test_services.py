import csv
import os
import tempfile

import pytest

from database import initialize_database
from services import (
    DRAFT,
    PUBLISHED,
    READY_TO_PUBLISH,
    SYNC_FAILED,
    approve_for_publishing,
    create_product,
    create_sync_log,
    get_product,
    list_sync_logs,
    synchronize_demo,
    transition_status,
    validate_product,
)


@pytest.fixture
def temp_db():
    handle, path = tempfile.mkstemp(suffix=".db")
    os.close(handle)
    initialize_database(path)
    yield path
    os.unlink(path)


def valid_product(**overrides):
    product = {
        "sku": "TEST-001",
        "name": "Test Product",
        "description": "A complete product description.",
        "price": 25.5,
        "category": "Test",
        "brand": "Test Brand",
        "tags": ["test"],
        "attributes": {"color": "Blue"},
        "stock_quantity": 10,
        "status": DRAFT,
    }
    product.update(overrides)
    return product


def test_validate_product_accepts_valid_product(temp_db):
    assert validate_product(valid_product(), temp_db)["valid"] is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("sku", ""),
        ("description", ""),
        ("category", ""),
    ],
)
def test_validate_product_missing_required_fields(temp_db, field, value):
    product = valid_product(**{field: value})
    result = validate_product(product, temp_db)
    assert result["valid"] is False


@pytest.mark.parametrize("price", [-1, "invalid"])
def test_validate_product_rejects_invalid_prices(temp_db, price):
    result = validate_product(valid_product(price=price), temp_db)
    assert result["valid"] is False


def test_duplicate_sku(temp_db):
    product_id = create_product(valid_product(), temp_db)
    duplicate = valid_product(id=None)
    duplicate["sku"] = "TEST-001"
    result = validate_product(duplicate, temp_db)
    assert result["valid"] is False
    assert "SKU already exists." in result["errors"]


def test_status_transition(temp_db):
    product_id = create_product(valid_product(), temp_db)
    approve_for_publishing(product_id, temp_db)
    transition_status(product_id, PUBLISHED, temp_db)


def test_demo_synchronization(temp_db):
    product_id = create_product(valid_product(), temp_db)
    product = valid_product(id=product_id)
    product["id"] = product_id
    result = synchronize_demo(product, temp_db)
    assert result["success"] is True
    assert "no external store" in result["message"]


def test_sync_log_creation(temp_db):
    product_id = create_product(valid_product(), temp_db)
    create_sync_log(product_id, "TEST-001", "Demo Sync", "Demo", "Success", "Test", temp_db)
    logs = list_sync_logs(temp_db)
    assert len(logs) == 1
    assert logs[0]["status"] == "Success"


def test_meta_description_is_persisted(temp_db):
    product_id = create_product(valid_product(meta_description="A concise search snippet."), temp_db)
    assert get_product(product_id, temp_db)["meta_description"] == "A concise search snippet."
