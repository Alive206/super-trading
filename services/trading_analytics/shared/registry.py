from __future__ import annotations

import base64
import json
import logging
import threading
import urllib.error
import urllib.request
from typing import Any, Self

log = logging.getLogger(__name__)


def _b64(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def _first_json(raw: bytes) -> dict[str, Any]:
    text = raw.strip()
    if not text:
        return {}
    body = json.loads(text.splitlines()[0])
    if not isinstance(body, dict):
        raise ValueError("etcd gateway returned a non-object body")
    return body


class EtcdRegistrar:
    """Registers one instance under <prefix>/<service>/<leaseID> via the etcd v3 HTTP gateway."""

    def __init__(
        self,
        endpoints: list[str],
        service: str,
        value: str,
        ttl: int = 10,
        prefix: str = "/super-trading",
    ) -> None:
        base = endpoints[0].rstrip("/")
        self.base = base if base.startswith("http") else f"http://{base}"
        self.key_prefix = f"{prefix.rstrip('/')}/{service.strip('/')}"
        self.value = value
        self.ttl = ttl
        self.lease_id: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return _first_json(resp.read())

    def register(self) -> None:
        grant = self._post("/v3/lease/grant", {"TTL": str(self.ttl)})
        lease_id = str(grant["ID"])
        key = f"{self.key_prefix}/{lease_id}"
        self._post("/v3/kv/put", {"key": _b64(key), "value": _b64(self.value), "lease": lease_id})
        self.lease_id = lease_id
        log.info("registered %s = %s", key, self.value)

    def _lease_alive(self) -> bool:
        if self.lease_id is None:
            return False
        body = self._post("/v3/lease/keepalive", {"ID": self.lease_id})
        result = body.get("result", {})
        return int(result.get("TTL", 0)) > 0

    def _loop(self) -> None:
        interval = max(1, self.ttl // 3)
        while not self._stop.wait(interval):
            try:
                if not self._lease_alive():
                    log.warning("etcd lease %s expired, registering again", self.lease_id)
                    self.register()
            except (OSError, KeyError, ValueError) as exc:
                log.warning("etcd keepalive failed: %s", exc)
                self.lease_id = None

    def start(self) -> Self:
        self.register()
        self._thread = threading.Thread(target=self._loop, name="etcd-keepalive", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        if self.lease_id is None:
            return
        try:
            self._post("/v3/lease/revoke", {"ID": self.lease_id})
            log.info("revoked lease %s", self.lease_id)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("etcd revoke failed: %s", exc)
        self.lease_id = None
