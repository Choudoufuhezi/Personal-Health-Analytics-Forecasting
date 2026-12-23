import re
from collections.abc import Mapping

import httpx

from app.vision.base import VisionProvider
from app.vision.gemini import Gemini
from app.vision.openai_compatible import OpenAICompatible


class ConfigurationError(ValueError):
    """Safe to show without echoing credentials."""


def compatible_endpoint(value: str) -> str:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise ConfigurationError("Invalid VISION_BASE_URL.") from None
    local = url.host in {"localhost", "127.0.0.1", "::1"}
    if not url.host or not (url.scheme == "https" or (local and url.scheme == "http")):
        raise ConfigurationError("Set VISION_BASE_URL to HTTPS or loopback HTTP including /v1.")
    if url.userinfo or "?" in value or "#" in value or not value.isprintable():
        raise ConfigurationError("Remove credentials, query and fragment from VISION_BASE_URL.")
    return str(url).rstrip("/")


def get_vision_provider(config: Mapping[str, str]) -> VisionProvider:
    name = (config.get("VISION_PROVIDER") or "gemini").strip().lower()
    model = config.get("VISION_MODEL", "").strip()
    if name == "gemini":
        model = model or config.get("GEMINI_MODEL", "").strip()
        key = config.get("GEMINI_API_KEY", "")
        if not key or not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
            raise ConfigurationError("Set GEMINI_API_KEY and VISION_MODEL (or GEMINI_MODEL).")
        return Gemini(model, key)

    if name not in {"openai", "openai_compatible"}:
        raise ConfigurationError("Choose gemini, openai or openai_compatible for VISION_PROVIDER.")
    if not model or not model.isprintable():
        raise ConfigurationError("Set VISION_MODEL for the selected provider.")
    if name == "openai":
        key = config.get("OPENAI_API_KEY", "")
        if not key:
            raise ConfigurationError("Set OPENAI_API_KEY for OpenAI.")
        if config.get("VISION_BASE_URL"):
            raise ConfigurationError("Select openai_compatible for a custom VISION_BASE_URL.")
        return OpenAICompatible(name, model, "https://api.openai.com/v1", key)

    endpoint = compatible_endpoint(config.get("VISION_BASE_URL", ""))
    # Never forward a cloud credential to another server.
    return OpenAICompatible(name, model, endpoint, config.get("VISION_API_KEY", ""))
