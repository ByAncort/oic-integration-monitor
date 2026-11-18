import json
import urllib.error


class OicError(Exception):
    """Error de autenticacion o de la API de OIC, con un mensaje legible. status: codigo HTTP, si lo hubo."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def http_error_text(e: urllib.error.HTTPError) -> str:
    try:
        body = e.read().decode("utf-8", "replace")
        j = json.loads(body)
        body = j.get("error_description") or j.get("detail") or j.get("title") or j.get("error") or body
    except Exception:
        pass
    return f"HTTP {e.code}: {str(body)[:300]}"
