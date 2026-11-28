"""etcd-based service discovery for Python clients.

The key layout matches go-zero discov and shared/registry.py: /super-trading/<service>/<leaseID>.

Behaviour mirrors pkg/discovery.Balancer on the Go side:
- Addresses are read from etcd by prefix and cached in memory.
- The cache is replaced only after a successful read. A transient etcd error keeps the last
  known addresses instead of emptying them.
- Next() round-robins over the cached list. It never talks to etcd on the request path.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger(__name__)

_PREFIX = "/super-trading"
_REFRESH_SECONDS = 5.0


def _b64(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def _prefix_range_end(prefix: str) -> str:
    """Return the exclusive upper bound for a prefix range: the last byte plus one."""
    if not prefix:
        raise ValueError("empty prefix")
    return prefix[:-1] + chr(ord(prefix[-1]) + 1)


class EtcdDiscovery:
    """Discovers the addresses of one service and round-robins over them."""

    def __init__(
        self,
        endpoints: list[str],
        service: str,
        refresh_seconds: float = _REFRESH_SECONDS,
    ) -> None:
        base = endpoints[0].rstrip("/")
        self._base = base if base.startswith("http") else f"http://{base}"
        self._prefix = f"{_PREFIX}/{service.strip('/')}/"
        self._refresh = refresh_seconds
        self._addrs: list[str] = []
        self._next = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            self._base + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            body: dict[str, Any] = json.loads(resp.read() or b"{}")
            return body

    def fetch(self) -> list[str]:
        """Read the current addresses from etcd. Raises on transport or decode errors."""
        body = self._post(
            "/v3/kv/range",
            {"key": _b64(self._prefix), "range_end": _b64(_prefix_range_end(self._prefix))},
        )
        out: list[str] = []
        for kv in body.get("kvs", []):
            value = base64.b64decode(kv["value"]).decode()
            if value:
                out.append(value)
        return sorted(out)

    def refresh(self) -> bool:
        """Refresh the cache. Returns False and keeps the old list on error."""
        try:
            addrs = self.fetch()
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            log.warning("discovery %s: refresh failed, keeping %d cached addrs: %s",
                        self._prefix, len(self._addrs), exc)
            return False
        with self._lock:
            self._addrs = addrs
        return True

    def next(self) -> str | None:
        """Round-robin over cached addresses. None when nothing is known yet."""
        with self._lock:
            if not self._addrs:
                return None
            addr = self._addrs[self._next % len(self._addrs)]
            self._next += 1
            return addr

    def addresses(self) -> list[str]:
        with self._lock:
            return list(self._addrs)

    def start(self) -> EtcdDiscovery:
        self.refresh()
        self._thread = threading.Thread(target=self._loop, name="discovery", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.wait(self._refresh):
            self.refresh()
