"""A deliberately strict HTTP client for external APIs (Version 5.4).

Learning notes – what can go wrong when an agent calls the outside world?
- **Slow or dead services:** every call has a short timeout; the agent must not hang for a minute.
- **SSRF:** if a URL could be influenced by the model or the guest, the server could be tricked into calling
  internal addresses. Here the hosts are a fixed allow-list in code and URLs are never built from model input.
- **Huge or hostile responses:** responses are size-limited and parsed into strict Pydantic models. Only
  numbers and known codes reach the model – no free text from a third party, so no prompt injection.
- **Data protection:** requests contain only what the API needs (coordinates of the hotel, currency codes),
  never guest data.
- **Observability:** every call is counted with latency, cache hits and errors (AI Lab → Integrationen).
"""

import json
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

USER_AGENT = "HotelAgentLab/0.9 (open-source learning project)"
MAX_RESPONSE_BYTES = 200_000


class IntegrationError(RuntimeError):
    """The external service failed – the agent gets a short, honest message, never invented data."""


@dataclass
class CallStats:
    calls: int = 0
    cache_hits: int = 0
    errors: int = 0
    last_error: str | None = None
    last_called_at: float | None = None
    latencies_ms: deque = field(default_factory=lambda: deque(maxlen=50))

    def as_dict(self) -> dict[str, Any]:
        lat = list(self.latencies_ms)
        return {
            "calls": self.calls, "cache_hits": self.cache_hits, "errors": self.errors, "last_error": self.last_error,
            "avg_latency_ms": round(sum(lat) / len(lat), 1) if lat else None,
            "last_latency_ms": lat[-1] if lat else None,
        }


class SafeHttp:
    """GET-only JSON client restricted to an allow-list of HTTPS hosts."""

    def __init__(self, allowed_hosts: set[str], timeout: float, transport: httpx.BaseTransport | None = None):
        self.allowed_hosts = frozenset(allowed_hosts)
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout), transport=transport, follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )

    def get_json(self, url: str, params: dict[str, Any], stats: CallStats) -> Any:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in self.allowed_hosts:
            raise IntegrationError(f"Host not allowed: {parts.hostname}")  # defence in depth – URLs are fixed
        t0 = time.perf_counter()
        stats.calls += 1
        stats.last_called_at = time.time()
        try:
            with self._client.stream("GET", url, params=params) as response:
                if response.status_code != 200:
                    raise IntegrationError(f"HTTP {response.status_code}")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise IntegrationError("Response too large")
            return json.loads(body)
        except IntegrationError as exc:
            stats.errors += 1
            stats.last_error = str(exc)
            raise
        except httpx.TimeoutException as exc:
            stats.errors += 1
            stats.last_error = "timeout"
            raise IntegrationError("The service did not answer in time") from exc
        except (httpx.HTTPError, ValueError) as exc:
            stats.errors += 1
            stats.last_error = type(exc).__name__
            raise IntegrationError("The service is not reachable") from exc
        finally:
            stats.latencies_ms.append(round((time.perf_counter() - t0) * 1000, 1))


class TTLCache:
    """Tiny thread-safe cache: weather and exchange rates do not change every second, and free APIs have limits."""

    def __init__(self, ttl_seconds: float):
        self.ttl = ttl_seconds
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        with self._lock:
            hit = self._data.get(key)
            if hit and time.monotonic() - hit[0] < self.ttl:
                return hit[1]
            self._data.pop(key, None)
            return None

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            if len(self._data) > 256:
                self._data.clear()
            self._data[key] = (time.monotonic(), value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
