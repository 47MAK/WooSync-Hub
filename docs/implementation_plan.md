# WooSync Hub Implementation Plan

## Phase 1 – Foundations

Create the Python package structure, SQLite schema, environment configuration, dependencies, and sample data.

## Phase 2 – Data and Business Logic

Implement product CRUD, JSON-backed tags and attributes, validation, status transitions, CSV import/export, dashboard statistics, demo synchronization, live synchronization, and history logs.

## Phase 3 – Integrations

Implement the Ollama structured JSON prompt and the WooCommerce REST API client. Detect whether Live credentials are complete. Keep Demo and Live behavior visibly separate.

## Phase 4 – Streamlit Interface

Build dashboard, catalog, AI assistant, publishing, synchronization, and log pages with clear loading, success, warning, and error states.

## Module breakdown

- `config.py`: environment and settings
- `database.py`: SQLite connection, schema, initialization
- `services.py`: validation and core workflows
- `integrations/ollama_client.py`: local AI generation
- `integrations/woocommerce_client.py`: WooCommerce API
- `app.py`: Streamlit UI

## Architecture

The Streamlit UI calls service functions. Service functions use SQLite and external integrations. External API credentials remain in environment variables and are never rendered or logged.

## Database design

### products

Stores editable catalog fields and status. `sku` is unique, and structured tags/attributes are JSON text.

### remote_products

Stores local representations of successfully synchronized Demo or Live records with product foreign key and sync timestamp.

### sync_logs

Stores operation, mode, status, message, SKU, product foreign key, and timestamp.

## End-to-end workflow

1. Import or create a product.
2. Optionally use Phi-3 to enrich and edit product content.
3. Run validation.
4. Move a valid product to Needs Review or Ready to Publish.
5. Review and explicitly approve it.
6. Synchronize in Demo or Live mode.
7. Update status and inspect the sync log.

## Testing strategy

pytest validates required fields, price and stock rules, duplicate SKUs, status transitions, demo synchronization, and log creation. External interactions are not required for tests. Temporary SQLite databases isolate test state.

## Future roadmap

- WooCommerce media and variant support
- Scheduled synchronization jobs
- CSV mapping templates
- Authentication and role-based approvals
- Audit history and rollback
- AI agents that contribute product enrichment
