import json
import logging
from json import JSONDecodeError
from urllib import error, request

from config import get_settings


logger = logging.getLogger(__name__)

STRING_FIELDS = ("seo_title", "description", "meta_description", "category")


class OllamaUnavailableError(RuntimeError):
    """Ollama could not be reached or could not run the requested model."""


class OllamaResponseError(RuntimeError):
    """Ollama responded, but its response could not be parsed."""


class GeneratedProductContent(dict):
    def __init__(self, content: dict, issues: list[str]):
        super().__init__(content)
        self.issues = issues


def _extract_json_object(raw: str) -> dict:
    decoder = json.JSONDecoder()
    last_error = None
    for index, character in enumerate(raw):
        if character != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(raw[index:])
        except JSONDecodeError as exc:
            last_error = exc
            continue
        if isinstance(parsed, dict):
            return parsed

    if last_error:
        raise OllamaResponseError(
            "The AI response contains invalid or incomplete JSON "
            f"(line {last_error.lineno}, column {last_error.colno}: {last_error.msg})."
        ) from last_error
    raise OllamaResponseError("The AI response did not contain a JSON object.")


def parse_product_content(raw: str) -> tuple[dict, list[str]]:
    """Extract and normalize model output to the UI's six-field contract."""
    parsed = _extract_json_object(raw)
    if "seo_title" not in parsed and "title" in parsed:
        parsed["seo_title"] = parsed["title"]

    content = {}
    issues = []
    for field in STRING_FIELDS:
        value = parsed.get(field)
        if isinstance(value, str):
            content[field] = value.strip()
        else:
            content[field] = ""
            if field not in parsed:
                issues.append(f"Missing field '{field}'; left blank.")
            else:
                issues.append(f"Field '{field}' must be a string; left blank.")
        if not content[field] and not any(issue.startswith(f"Missing field '{field}'") or issue.startswith(f"Field '{field}'") for issue in issues):
            issues.append(f"Field '{field}' is empty.")

    tags = parsed.get("tags")
    if isinstance(tags, list):
        content["tags"] = [tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()]
        if len(content["tags"]) != len(tags):
            issues.append("Some non-string or empty tag values were ignored.")
    elif isinstance(tags, str):
        content["tags"] = [tag.strip() for tag in tags.split(",") if tag.strip()]
    else:
        content["tags"] = []
        if "tags" not in parsed:
            issues.append("Missing field 'tags'; left blank.")
        else:
            issues.append("Field 'tags' must be an array of strings; left blank.")
    if not content["tags"] and not any(issue.startswith("Missing field 'tags'") or issue.startswith("Field 'tags'") for issue in issues):
        issues.append("Field 'tags' is empty.")

    attributes = parsed.get("attributes")
    if isinstance(attributes, dict):
        normalized_attributes = {}
        for key, value in attributes.items():
            if not isinstance(key, str) or not key.strip():
                issues.append("An attribute with an invalid key was ignored.")
            elif isinstance(value, str):
                normalized_attributes[key.strip()] = value
            elif isinstance(value, (int, float, bool)):
                normalized_attributes[key.strip()] = str(value)
            else:
                issues.append(f"Attribute '{key}' must have a string value; it was ignored.")
        content["attributes"] = normalized_attributes
    else:
        content["attributes"] = {}
        if "attributes" not in parsed:
            issues.append("Missing field 'attributes'; left blank.")
        else:
            issues.append("Field 'attributes' must be an object; left blank.")
    if not content["attributes"] and not any(issue.startswith("Missing field 'attributes'") or issue.startswith("Field 'attributes'") for issue in issues):
        issues.append("Field 'attributes' is empty.")

    return content, issues


def _model_error_message(exc: error.HTTPError, model: str) -> str:
    try:
        body = exc.read().decode("utf-8", errors="replace")
    except OSError:
        body = ""
    if exc.code == 404 or "model not found" in body.lower():
        return (
            f"Ollama model '{model}' was not found. Install it with "
            f"`ollama pull {model}`, then retry."
        )
    detail = body.strip()
    if detail:
        try:
            payload = json.loads(detail)
            detail = str(payload.get("error", detail))
        except JSONDecodeError:
            pass
        detail = detail[:500]
        return f"Ollama request failed (HTTP {exc.code}): {detail}"
    return f"Ollama request failed with HTTP {exc.code}."


def generate_product_content(product: dict) -> dict:
    settings = get_settings()
    product_details = {
        "name": product.get("name", ""),
        "description": product.get("description", ""),
        "brand": product.get("brand", ""),
        "category": product.get("category", ""),
        "attributes": product.get("attributes", ""),
    }
    prompt = f"""
You are an e-commerce product information assistant. Use only facts supplied below.
Return exactly one valid JSON object with ALL SIX keys and the exact types shown:
{{
  "seo_title": "string",
  "description": "string",
  "meta_description": "string",
  "category": "string",
  "tags": ["string"],
  "attributes": {{"key": "value"}}
}}

Requirements:
- Include every key, even when its value is unknown.
- Use an empty string for unknown string values, an empty array for unknown tags,
  and an empty object for unknown attributes.
- Do not guess or invent product specifications, materials, dimensions, performance,
  certifications, or other factual claims not present in the input.
- seo_title should be concise and search-friendly, using only supported product facts.
- description should be clear, professional, and based only on the supplied details.
- meta_description should be under 160 characters and factual.
- category may reuse the supplied category; only suggest another if clearly appropriate.
- tags must be an array of strings. attributes must be an object with string values.
- Do not add a markdown code fence, comments, keywords, or text outside the JSON object.

Product details (JSON):
{json.dumps(product_details, ensure_ascii=False)}
"""
    payload = json.dumps({
        "model": settings.ollama_model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }).encode("utf-8")
    req = request.Request(
        f"{settings.ollama_base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except error.HTTPError as exc:
        raise OllamaUnavailableError(_model_error_message(exc, settings.ollama_model)) from exc
    except (error.URLError, TimeoutError, ConnectionError) as exc:
        raise OllamaUnavailableError(
            f"Could not connect to Ollama at {settings.ollama_base_url}. "
            f"Confirm Ollama is running and model '{settings.ollama_model}' is installed."
        ) from exc
    except JSONDecodeError as exc:
        raise OllamaResponseError("Ollama returned an invalid API response envelope.") from exc

    if not isinstance(result, dict):
        raise OllamaResponseError("Ollama returned an API response that is not a JSON object.")
    if result.get("error"):
        detail = str(result["error"])
        if "model" in detail.lower() and "not found" in detail.lower():
            raise OllamaUnavailableError(
                f"Ollama model '{settings.ollama_model}' was not found. "
                f"Install it with `ollama pull {settings.ollama_model}`, then retry."
            )
        raise OllamaUnavailableError(f"Ollama returned an error: {detail}")

    raw = result.get("response")
    if not isinstance(raw, str) or not raw.strip():
        raise OllamaResponseError("Ollama returned an empty or missing 'response' field.")

    # Keep raw output in local debug logs only; never render it directly in the UI.
    logger.debug("Raw Ollama model response: %s", raw[:4000])
    content, issues = parse_product_content(raw)
    for issue in issues:
        logger.warning("Ollama response validation: %s", issue)
    return GeneratedProductContent(content, issues)
