import io
import json
from urllib.error import HTTPError, URLError
from unittest.mock import patch

import pytest

from config import Settings
from integrations.ollama_client import (
    OllamaResponseError,
    OllamaUnavailableError,
    generate_product_content,
    parse_product_content,
)


EXPECTED_FIELDS = {
    "seo_title",
    "description",
    "meta_description",
    "category",
    "tags",
    "attributes",
}


def valid_response():
    return {
        "seo_title": "Everyday Ceramic Mug",
        "description": "A ceramic mug for everyday use.",
        "meta_description": "A practical ceramic mug for everyday use.",
        "category": "Drinkware",
        "tags": ["ceramic", "mug"],
        "attributes": {"material": "Ceramic"},
    }


def test_parse_valid_phi_response():
    content, issues = parse_product_content(json.dumps(valid_response()))

    assert set(content) == EXPECTED_FIELDS
    assert content == valid_response()
    assert issues == []


def test_parse_markdown_fence_and_surrounding_explanation():
    raw = (
        "Here is the requested product content:\n```json\n"
        + json.dumps(valid_response())
        + "\n```\nI used only the supplied product details."
    )

    content, issues = parse_product_content(raw)

    assert content == valid_response()
    assert issues == []


def test_incomplete_response_is_normalized_and_reports_actual_fields():
    raw = json.dumps({
        "seo_title": "Basic Mug",
        "description": "A basic mug.",
        "tags": "mug, kitchen",
    })

    content, issues = parse_product_content(raw)

    assert set(content) == EXPECTED_FIELDS
    assert content["meta_description"] == ""
    assert content["category"] == ""
    assert content["tags"] == ["mug", "kitchen"]
    assert content["attributes"] == {}
    assert any("meta_description" in issue for issue in issues)
    assert any("category" in issue for issue in issues)
    assert any("attributes" in issue for issue in issues)


def test_invalid_field_types_are_left_empty_and_reported():
    raw = json.dumps({
        "seo_title": 42,
        "description": "A valid description.",
        "meta_description": "Short.",
        "category": "Home",
        "tags": {"not": "an array"},
        "attributes": ["not", "an object"],
    })

    content, issues = parse_product_content(raw)

    assert content["seo_title"] == ""
    assert content["tags"] == []
    assert content["attributes"] == {}
    assert any("seo_title" in issue for issue in issues)
    assert any("tags" in issue for issue in issues)
    assert any("attributes" in issue for issue in issues)


@pytest.mark.parametrize(
    "raw",
    [
        "The model did not return JSON.",
        "```json\n{ not valid JSON }\n```",
    ],
)
def test_invalid_phi_response_has_actionable_parse_error(raw):
    with pytest.raises(OllamaResponseError, match="JSON"):
        parse_product_content(raw)


def test_generation_sends_schema_prompt_and_parses_api_response():
    api_response = json.dumps({"response": json.dumps(valid_response())}).encode()
    settings = Settings(
        "http://localhost:11434",
        "phi3",
        "",
        "",
        "",
        "woosync.db",
    )
    product = {"name": "Ceramic Mug", "description": "A basic mug."}

    with (
        patch("integrations.ollama_client.get_settings", return_value=settings),
        patch("integrations.ollama_client.request.urlopen", return_value=io.BytesIO(api_response)) as urlopen,
    ):
        content = generate_product_content(product)

    assert content == valid_response()
    payload = json.loads(urlopen.call_args.args[0].data.decode())
    assert payload["model"] == "phi3"
    assert '"seo_title"' in payload["prompt"]
    assert '"meta_description"' in payload["prompt"]
    assert '"keywords"' not in payload["prompt"]


def test_generation_reports_model_not_found():
    settings = Settings(
        "http://localhost:11434",
        "phi3",
        "",
        "",
        "",
        "woosync.db",
    )
    missing_model = HTTPError(
        "http://localhost:11434/api/generate",
        404,
        "Not Found",
        {},
        io.BytesIO(b'{"error":"model not found"}'),
    )
    with (
        patch("integrations.ollama_client.get_settings", return_value=settings),
        patch("integrations.ollama_client.request.urlopen", side_effect=missing_model),
    ):
        with pytest.raises(OllamaUnavailableError, match="ollama pull phi3"):
            generate_product_content({"name": "Ceramic Mug"})


def test_generation_reports_connection_failure():
    settings = Settings(
        "http://localhost:11434",
        "phi3",
        "",
        "",
        "",
        "woosync.db",
    )
    with (
        patch("integrations.ollama_client.get_settings", return_value=settings),
        patch(
            "integrations.ollama_client.request.urlopen",
            side_effect=URLError("connection refused"),
        ),
    ):
        with pytest.raises(OllamaUnavailableError, match="Could not connect to Ollama"):
            generate_product_content({"name": "Ceramic Mug"})
