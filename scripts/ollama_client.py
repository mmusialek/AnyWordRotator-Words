"""Shared Ollama client with robust host resolution.

``OLLAMA_HOST`` is primarily a *bind* address for the Ollama server
(e.g. ``0.0.0.0`` = listen on all interfaces). The ollama Python client
picks up the same variable and would try to *connect* to that address
verbatim — and connecting to ``0.0.0.0`` fails on Windows. This module
resolves a connectable URL and exposes a single configured client used
by ``translate.py`` and ``verify_translation.py``.
"""

import os

from ollama import Client

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"

# Addresses that mean "all interfaces" (a bind address, not a connect address).
_UNSPECIFIED = {"0.0.0.0", "::", "", ":::"}


def resolve_ollama_host() -> str:
    """Return a connectable Ollama server URL based on OLLAMA_HOST / defaults."""
    raw = (os.environ.get("OLLAMA_HOST") or "").strip()
    if not raw:
        return DEFAULT_OLLAMA_HOST

    scheme = "http://"
    for prefix in ("https://", "http://"):
        if raw.startswith(prefix):
            scheme = prefix
            raw = raw[len(prefix):]
            break

    hostport = raw.split("/", 1)[0]

    # No explicit port: leave as-is (the client fills in the default 11434),
    # unless the host itself is an unspecified address.
    if ":" not in hostport:
        if hostport.strip("[]") in _UNSPECIFIED:
            return f"{scheme}127.0.0.1:11434"
        return scheme + hostport

    host, _, port = hostport.rpartition(":")
    if host.strip("[]") in _UNSPECIFIED:
        host = "127.0.0.1"
    return f"{scheme}{host}:{port}"


def available_model_names(cl: Client | None = None) -> list[str]:
    """Return installed model names.

    Compatible with both old (plain dicts) and new (pydantic ``ListResponse``)
    ollama-python response shapes.
    """
    cl = cl or client
    response = cl.list()
    models = response.get("models", []) if isinstance(response, dict) else response.models

    names: list[str] = []
    for m in models:
        if isinstance(m, dict):
            name = m.get("model") or m.get("name")
        else:
            name = getattr(m, "model", None) or getattr(m, "name", None)
        if name:
            names.append(name)
    return names


client = Client(host=resolve_ollama_host())
