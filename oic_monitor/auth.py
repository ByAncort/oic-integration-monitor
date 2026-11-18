import base64
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .errors import OicError, http_error_text


class TokenProvider:
    """OAuth2 client_credentials contra IDCS / Identity Domain. Renueva el token antes de que expire."""

    def __init__(self, token_url, client_id, client_secret, scope):
        missing = [n for n, v in (("token_url", token_url), ("client_id", client_id),
                                  ("client_secret", client_secret), ("scope", scope)) if not v]
        if missing:
            raise OicError(f"Faltan datos de OAuth: {', '.join(missing)}")
        self.token_url, self.scope = token_url, scope
        self._basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        self._token, self._expires = None, 0.0
        self._lock = threading.Lock()

    def get(self, force=False) -> str:
        with self._lock:
            if force or not self._token or time.time() > self._expires - 120:
                body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": self.scope}).encode()
                req = urllib.request.Request(self.token_url, data=body, method="POST", headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Authorization": f"Basic {self._basic}",
                    "Accept": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    raise OicError(f"No se pudo obtener el token OAuth ({http_error_text(e)}). "
                                   "Revisa Client ID, Client Secret y Scope.") from None
                except (urllib.error.URLError, OSError) as e:
                    raise OicError(f"No se pudo contactar el servidor de tokens ({self.token_url}). "
                                   f"Revisa la Token URL y tu conexion/VPN. Detalle: {e}") from None
                self._token = data["access_token"]
                self._expires = time.time() + int(data.get("expires_in", 3600))
            return self._token
