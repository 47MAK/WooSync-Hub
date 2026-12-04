import io
import json

import pandas as pd
import streamlit as st

from config import get_settings
from database import initialize_database
from integrations.ollama_client import (
    OllamaResponseError,
    OllamaUnavailableError,
    generate_product_content,
)
from integrations.woocommerce_client import is_live_configured
from services import (
    DRAFT,
    NEEDS_REVIEW,
    READY_TO_PUBLISH,
    PUBLISHED,
    SYNC_FAILED,
    VALID_STATUSES,
    approve_for_publishing,
    create_product,
    delete_product,
    export_products_csv,
    get_dashboard_stats,
    get_product,
    import_products_csv,
    list_products,
    list_sync_logs,
    synchronize_demo,
    synchronize_live,
    validate_product,
)


st.set_page_config(
    page_title="WooSync Hub",
    page_icon="🔄",
    layout="wide",
)

st.markdown(
    """
    <style>
    div[data-testid="stHorizontalBlock"] > div:nth-child(1) [data-testid="stMetric"] {
        --metric-accent: #2563eb;
    }
    div[data-testid="stHorizontalBlock"] > div:nth-child(2) [data-testid="stMetric"] {
        --metric-accent: #15803d;
    }
    div[data-testid="stHorizontalBlock"] > div:nth-child(3) [data-testid="stMetric"] {
        --metric-accent: #b45309;
    }
    div[data-testid="stHorizontalBlock"] > div:nth-child(4) [data-testid="stMetric"] {
        --metric-accent: #0f766e;
    }
    div[data-testid="stHorizontalBlock"] > div:nth-child(5) [data-testid="stMetric"] {
        --metric-accent: #b91c1c;
    }
    [data-testid="stMetric"] {
        box-sizing: border-box;
        background: #ffffff !important;
        border: 1px solid #dbe3ec !important;
        border-left: 4px solid var(--metric-accent, #2563eb) !important;
        border-radius: 12px !important;
        padding: 16px 18px !important;
        min-height: 104px;
        color: #172033 !important;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.08);
    }
    [data-testid="stMetric"] [data-testid="stMetricLabel"],
    [data-testid="stMetric"] [data-testid="stMetricLabel"] p {
        color: #475569 !important;
        font-weight: 600 !important;
        opacity: 1 !important;
    }
    [data-testid="stMetric"] [data-testid="stMetricValue"],
    [data-testid="stMetric"] [data-testid="stMetricValue"] div {
        color: var(--metric-accent, #172033) !important;
        font-weight: 750 !important;
        opacity: 1 !important;
    }
    [data-testid="stMetric"] [data-testid="stMetricDelta"] {
        color: #475569 !important;
    }
    .block-container { padding-top: 2rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

initialize_database()
settings = get_settings()

st.sidebar.title("WooSync Hub")
st.sidebar.caption("AI-Powered Product Management")
page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Product Catalog", "AI Assistant", "Publishing", "Synchronization", "Sync Logs"],
)

if is_live_configured():
    st.sidebar.success("Live Mode")
else:
    st.sidebar.info("Demo Mode")

st.title("WooSync Hub – AI-Powered Product Management")
st.caption("Centralize, enrich, validate, and synchronize your e-commerce product data.")


def parse_json_field(value, default):
    if not value:
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def product_editor(key_prefix: str, product: dict | None = None):
    product = product or {}
    tags = parse_json_field(product.get("tags"), [])
    attributes = parse_json_field(product.get("attributes"), {})
    if isinstance(tags, list):
        tags_text = ", ".join(str(tag) for tag in tags)
    else:
        tags_text = str(tags)
    attributes_text = json.dumps(attributes, ensure_ascii=False) if isinstance(attributes, dict) else "{}"

    with st.form(f"{key_prefix}_form"):
        c1, c2 = st.columns(2)
        with c1:
            sku = st.text_input("SKU *", value=product.get("sku", ""), key=f"{key_prefix}_sku")
            name = st.text_input("Product name *", value=product.get("name", ""), key=f"{key_prefix}_name")
            price = st.number_input("Price", min_value=-1.0, value=float(product.get("price", 0) or 0), step=0.5, key=f"{key_prefix}_price")
            category = st.text_input("Category *", value=product.get("category", ""), key=f"{key_prefix}_category")
            brand = st.text_input("Brand", value=product.get("brand", ""), key=f"{key_prefix}_brand")
        with c2:
            stock = st.number_input("Stock quantity", min_value=-1, value=int(product.get("stock_quantity", 0) or 0), step=1, key=f"{key_prefix}_stock")
            status = st.selectbox("Status", VALID_STATUSES, index=max(0, VALID_STATUSES.index(product.get("status", DRAFT))) if product else 0, key=f"{key_prefix}_status")
            tags_input = st.text_input("Tags (comma separated)", value=tags_text, key=f"{key_prefix}_tags")
            attributes_input = st.text_area("Attributes (JSON)", value=attributes_text, height=100, key=f"{key_prefix}_attributes")
            meta_description = st.text_input(
                "Meta description",
                value=product.get("meta_description", ""),
                key=f"{key_prefix}_meta_description",
            )
            description = st.text_area("Description *", value=product.get("description", ""), height=140, key=f"{key_prefix}_description")
        submitted = st.form_submit_button("Save product", use_container_width=True)

    if submitted:
        try:
            attributes_value = json.loads(attributes_input)
            if not isinstance(attributes_value, dict):
                st.error("Attributes must be a JSON object.")
                return None
        except json.JSONDecodeError as exc:
            st.error(f"Attributes contains invalid JSON: {exc}")
            return None
        return {
            "sku": sku,
            "name": name,
            "description": description,
            "meta_description": meta_description,
            "price": price,
            "category": category,
            "brand": brand,
            "tags": [tag.strip() for tag in tags_input.split(",") if tag.strip()],
            "attributes": attributes_value,
            "stock_quantity": stock,
            "status": status,
        }
    return None


if page == "Dashboard":
    stats = get_dashboard_stats()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total products", stats["total"] or 0)
    c2.metric("Ready to publish", stats["ready"] or 0)
    c3.metric("Requires review", stats["review"] or 0)
    c4.metric("Published", stats["published"] or 0)
    c5.metric("Sync failures", stats["failed"] or 0)

    left, right = st.columns([2, 1])
    with left:
        st.subheader("Recent synchronization activity")
        logs = list_sync_logs(limit=10)
        if logs:
            st.dataframe(pd.DataFrame(logs), use_container_width=True, hide_index=True)
        else:
            st.info("No synchronization activity yet.")
    with right:
        chart_data = pd.DataFrame({
            "Status": ["Ready", "Review", "Published", "Failed"],
            "Count": [
                stats["ready"] or 0,
                stats["review"] or 0,
                stats["published"] or 0,
                stats["failed"] or 0,
            ],
        })
        st.subheader("Product status")
        st.bar_chart(chart_data.set_index("Status"))


elif page == "Product Catalog":
    tab_add, tab_manage, tab_import = st.tabs(["Add product", "Manage catalog", "Import / Export"])

    with tab_add:
        new_product = product_editor("add")
        if new_product:
            try:
                product_id = create_product(new_product)
                st.success(f"Product created (ID {product_id}).")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    with tab_manage:
        sc1, sc2 = st.columns([3, 1])
        search = sc1.text_input("Search", placeholder="Name, SKU, category, or brand")
        status_filter = sc2.selectbox("Filter status", [""] + list(VALID_STATUSES))
        products = list_products(search=search, status=status_filter)
        if products:
            display = pd.DataFrame(products)
            st.dataframe(display[["id", "sku", "name", "price", "category", "stock_quantity", "status"]], use_container_width=True, hide_index=True)

            selected_id = st.selectbox(
                "Select product to edit",
                options=[p["id"] for p in products],
                format_func=lambda pid: f"{pid} – {next(p['sku'] for p in products if p['id'] == pid)}",
            )
            selected = get_product(selected_id)
            edited = product_editor(f"edit_{selected_id}", selected)
            if edited:
                try:
                    from services import update_product
                    update_product(selected_id, edited)
                    st.success("Product updated.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

            if st.checkbox("Confirm deletion"):
                if st.button("Delete selected product", type="primary"):
                    delete_product(selected_id)
                    st.success("Product deleted.")
                    st.rerun()
        else:
            st.info("No products found.")

    with tab_import:
        uploaded = st.file_uploader("Import products CSV", type=["csv"])
        if uploaded:
            result = import_products_csv(uploaded.getvalue().decode("utf-8-sig"))
            c1, c2 = st.columns(2)
            c1.success(f"Imported: {result['imported']}")
            c2.warning(f"Skipped: {result['skipped']}")
            if result["errors"]:
                st.error("\n".join(result["errors"]))
        csv_data = export_products_csv()
        st.download_button(
            "Export catalog to CSV",
            data=csv_data,
            file_name="woosync_products.csv",
            mime="text/csv",
            use_container_width=True,
        )


elif page == "AI Assistant":
    st.subheader("AI Product Assistant")
    products = list_products()
    if not products:
        st.info("Add a product in the catalog before using AI enrichment.")
    else:
        selected_id = st.selectbox(
            "Product",
            [p["id"] for p in products],
            format_func=lambda pid: f"{next(p['sku'] for p in products if p['id'] == pid)} – {next(p['name'] for p in products if p['id'] == pid)}",
        )
        product = get_product(selected_id)
        if st.button("Generate with Phi-3", type="primary"):
            st.session_state["ai_content"] = None
            with st.spinner("Generating structured product content with Ollama..."):
                try:
                    st.session_state["ai_content"] = generate_product_content(product)
                except (OllamaUnavailableError, OllamaResponseError) as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"AI generation failed: {exc}")

        content = st.session_state.get("ai_content")
        if content:
            issues = getattr(content, "issues", [])
            if issues:
                st.warning(
                    "The model returned an incomplete or invalid field set. "
                    "Affected values were left blank or omitted; review them before saving."
                )
                with st.expander("AI response validation details"):
                    for issue in issues:
                        st.write(f"- {issue}")
            with st.form("ai_review"):
                title = st.text_input("SEO title", value=content.get("seo_title", ""))
                description = st.text_area("Description", value=content.get("description", ""), height=180)
                meta = st.text_input("Meta description", value=content.get("meta_description", ""))
                category = st.text_input("Suggested category", value=content.get("category", ""))
                tags = st.text_input("Tags", value=", ".join(content.get("tags", [])))
                attributes = st.text_area("Attributes JSON", value=json.dumps(content.get("attributes", {}), ensure_ascii=False), height=100)
                save_ai = st.form_submit_button("Review and save to product")
            if save_ai:
                try:
                    attributes_obj = json.loads(attributes)
                    if not isinstance(attributes_obj, dict):
                        raise ValueError("Attributes must be a JSON object.")
                except (json.JSONDecodeError, ValueError) as exc:
                    st.error(str(exc))
                else:
                    from services import update_product
                    updated = dict(product)
                    updated.update({
                        "name": title,
                        "description": description,
                        "meta_description": meta,
                        "category": category,
                        "tags": [tag.strip() for tag in tags.split(",") if tag.strip()],
                        "attributes": attributes_obj,
                    })
                    update_product(selected_id, updated)
                    st.success("AI-generated content saved.")


elif page == "Publishing":
    st.subheader("Human-approved publishing workflow")
    products = list_products()
    if not products:
        st.info("No products available.")
    else:
        selected_id = st.selectbox(
            "Select product",
            [p["id"] for p in products],
            format_func=lambda pid: f"{next(p['sku'] for p in products if p['id'] == pid)} – {next(p['name'] for p in products if p['id'] == pid)}",
        )
        product = get_product(selected_id)
        st.dataframe(pd.DataFrame([product]).T, use_container_width=True)
        result = validate_product(product)
        if result["valid"]:
            st.success("Validation passed.")
        else:
            st.error("Validation failed")
            for error in result["errors"]:
                st.write(f"- {error}")
        for warning in result["warnings"]:
            st.warning(warning)

        approved = st.checkbox("I have reviewed this product and approve it for publishing")
        if st.button("Approve for publishing", disabled=not approved or not result["valid"], type="primary"):
            approve_for_publishing(selected_id)
            st.success("Product marked Ready to Publish.")
            st.rerun()


elif page == "Synchronization":
    mode_label = "Live Mode" if is_live_configured() else "Demo Mode"
    st.subheader(f"Synchronization — {mode_label}")
    if is_live_configured():
        st.warning("Live Mode is enabled. Operations contact the configured WooCommerce store.")
    else:
        st.info("Demo Mode is active. Synchronizations are simulated and stored locally; no external store is contacted.")

    products = list_products(status=READY_TO_PUBLISH)
    if not products:
        st.info("No products are currently Ready to Publish.")
    else:
        selected_ids = st.multiselect(
            "Products",
            [p["id"] for p in products],
            default=[],
            format_func=lambda pid: f"{next(p['sku'] for p in products if p['id'] == pid)} – {next(p['name'] for p in products if p['id'] == pid)}",
        )
        if st.button("Synchronize selected products", type="primary", disabled=not selected_ids):
            progress = st.progress(0)
            successes = 0
            failures = 0
            for index, product_id in enumerate(selected_ids):
                product = get_product(product_id)
                if is_live_configured():
                    result = synchronize_live(product)
                else:
                    result = synchronize_demo(product)
                if result["success"]:
                    successes += 1
                    st.success(f"{product['sku']}: {result['message']}")
                else:
                    failures += 1
                    st.error(f"{product['sku']}: {result['message']}")
                progress.progress((index + 1) / len(selected_ids))
            st.caption(f"Completed: {successes} successful, {failures} failed.")


elif page == "Sync Logs":
    st.subheader("Synchronization history")
    logs = list_sync_logs(limit=500)
    if not logs:
        st.info("No synchronization logs yet.")
    else:
        frame = pd.DataFrame(logs)
        c1, c2, c3 = st.columns(3)
        mode = c1.selectbox("Mode", ["All"] + sorted(frame["sync_mode"].dropna().unique().tolist()))
        status = c2.selectbox("Status", ["All"] + sorted(frame["status"].dropna().unique().tolist()))
        sku = c3.text_input("Filter SKU")
        filtered = frame
        if mode != "All":
            filtered = filtered[filtered["sync_mode"] == mode]
        if status != "All":
            filtered = filtered[filtered["status"] == status]
        if sku:
            filtered = filtered[filtered["sku"].fillna("").str.contains(sku, case=False)]
        st.dataframe(filtered, use_container_width=True, hide_index=True)
