from typing import Any

from config import get_settings


class WooCommerceConfigurationError(RuntimeError):
    pass


class WooCommerceAPIError(RuntimeError):
    pass


def is_live_configured() -> bool:
    settings = get_settings()
    return bool(
        settings.woocommerce_store_url
        and settings.woocommerce_consumer_key
        and settings.woocommerce_consumer_secret
    )


def get_client():
    settings = get_settings()
    if not is_live_configured():
        raise WooCommerceConfigurationError(
            "Live WooCommerce credentials are not configured."
        )
    try:
        from woocommerce import API
    except ImportError as exc:
        raise WooCommerceConfigurationError(
            "The WooCommerce Python package is not installed."
        ) from exc
    return API(
        url=settings.woocommerce_store_url,
        consumer_key=settings.woocommerce_consumer_key,
        consumer_secret=settings.woocommerce_consumer_secret,
        wp_api=True,
        version="wc/v3",
        timeout=30,
    )


def check_connectivity() -> dict[str, Any]:
    client = get_client()
    try:
        response = client.get("system_status")
        if not response.ok:
            raise WooCommerceAPIError(f"WooCommerce returned HTTP {response.status_code}.")
        return {"success": True, "status_code": response.status_code, "data": response.json()}
    except Exception as exc:
        if isinstance(exc, WooCommerceAPIError):
            raise
        raise WooCommerceAPIError(f"Could not connect to WooCommerce: {exc}") from exc


def _payload(product: dict) -> dict[str, Any]:
    tags = product.get("tags") or []
    if isinstance(tags, str):
        try:
            import json
            tags = json.loads(tags)
        except json.JSONDecodeError:
            tags = [item.strip() for item in tags.split(",") if item.strip()]
    return {
        "name": product["name"],
        "sku": product["sku"],
        "description": product.get("description", ""),
        "regular_price": str(product.get("price", 0)),
        "categories": [{"name": product.get("category", "")}] if product.get("category") else [],
        "tags": [{"name": tag} for tag in tags] if isinstance(tags, list) else [],
        "stock_quantity": int(product.get("stock_quantity", 0) or 0),
        "manage_stock": True,
        "status": "draft",
    }


def match_product_by_sku(sku: str) -> dict[str, Any] | None:
    client = get_client()
    try:
        response = client.get("products", params={"sku": sku, "per_page": 100})
        if not response.ok:
            raise WooCommerceAPIError(f"WooCommerce returned HTTP {response.status_code}.")
        products = response.json()
        for item in products:
            if str(item.get("sku", "")).upper() == str(sku).upper():
                return item
        return None
    except WooCommerceAPIError:
        raise
    except Exception as exc:
        raise WooCommerceAPIError(f"Could not search WooCommerce products: {exc}") from exc


def create_product(product: dict) -> dict[str, Any]:
    client = get_client()
    try:
        response = client.post("products", data=_payload(product))
        if not response.ok:
            raise WooCommerceAPIError(f"WooCommerce returned HTTP {response.status_code}: {response.text}")
        return {"success": True, "data": response.json()}
    except WooCommerceAPIError:
        raise
    except Exception as exc:
        raise WooCommerceAPIError(f"Could not create WooCommerce product: {exc}") from exc


def update_product(remote_id: int, product: dict) -> dict[str, Any]:
    client = get_client()
    try:
        response = client.put(f"products/{remote_id}", data=_payload(product))
        if not response.ok:
            raise WooCommerceAPIError(f"WooCommerce returned HTTP {response.status_code}: {response.text}")
        return {"success": True, "data": response.json()}
    except WooCommerceAPIError:
        raise
    except Exception as exc:
        raise WooCommerceAPIError(f"Could not update WooCommerce product: {exc}") from exc
