"""Process-local, bounded engineering telemetry; never record payloads or identifiers."""
from collections import deque
from datetime import datetime, timezone
import json
import logging
from math import ceil
from statistics import mean
from threading import Lock
from time import monotonic, perf_counter

from app.benchmark import estimate, PRICING_AS_OF
from app.workflow import ProviderError

LOG = logging.getLogger("uvicorn.error")
REQUEST_LIMIT = 1000
PROVIDER_LIMIT = 500
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def latency(rows):
    values = sorted(row["elapsed_ms"] for row in rows)
    return {
        "mean_ms": round(mean(values), 1) if values else None,
        "p95_ms": values[ceil(0.95 * len(values)) - 1] if values else None,
    }


def request_summary(rows):
    return {
        "requests": len(rows),
        "client_errors": sum(400 <= row["status"] < 500 for row in rows),
        "server_errors": sum(row["status"] >= 500 for row in rows),
        **latency(rows),
    }


def provider_summary(rows):
    result = {
        "attempts": len(rows),
        "success": sum(row["outcome"] == "selected" for row in rows),
        "failures": sum(row["outcome"] != "selected" for row in rows),
        **latency(rows),
    }
    for field in ("input_tokens", "output_tokens", "estimated_usd"):
        values = [row[field] for row in rows if row[field] is not None]
        result[field] = sum(values) if values else None
        result[field + "_coverage"] = len(values)
    if result["estimated_usd"] is not None:
        result["estimated_usd"] = round(result["estimated_usd"], 9)
    return result


class Metrics:
    def __init__(self, request_limit=REQUEST_LIMIT, provider_limit=PROVIDER_LIMIT):
        self.requests = deque(maxlen=request_limit)
        self.providers = deque(maxlen=provider_limit)
        self.lock = Lock()
        self.started = timestamp()
        self.start_clock = monotonic()
        self.request_total = 0
        self.provider_total = 0

    def api(self, method, route, status, elapsed_ms):
        row = {"at": timestamp(), "method": method if method in METHODS else "OTHER",
               "route": route, "status": status, "elapsed_ms": elapsed_ms}
        with self.lock:
            self.requests.append(row)
            self.request_total += 1
        LOG.info("doctorai_metric %s", json.dumps({"event": "api_request", **row}, separators=(",", ":")))

    def inference(self, provider, source, outcome, elapsed_ms, trace, model):
        # Only fixed provider/source/outcome labels and numeric telemetry.
        # Never include returned model IDs, response IDs, raw errors or selections.
        row = {"at": timestamp(), "provider": provider, "source": source,
               "outcome": outcome, "elapsed_ms": elapsed_ms,
               "input_tokens": trace.input_tokens if trace else None,
               "output_tokens": trace.output_tokens if trace else None,
               "estimated_usd": estimate(model, trace)}
        with self.lock:
            self.providers.append(row)
            self.provider_total += 1
        LOG.info("doctorai_metric %s", json.dumps({"event": "provider_attempt", **row}, separators=(",", ":")))

    def snapshot(self):
        with self.lock:
            requests, providers = list(self.requests), list(self.providers)
            request_total, provider_total = self.request_total, self.provider_total
        route_groups = {}
        for row in requests:
            route_groups.setdefault((row["method"], row["route"]), []).append(row)
        provider_groups = {}
        for row in providers:
            provider_groups.setdefault((row["provider"], row["source"]), []).append(row)
        return {
            "started_at": self.started, "uptime_seconds": int(monotonic() - self.start_clock),
            "generated_at": timestamp(), "pricing_as_of": PRICING_AS_OF,
            "api": {**request_summary(requests), "total_since_start": request_total, "window_limit": self.requests.maxlen,
                    "routes": [{"method": k[0], "route": k[1], **request_summary(v)} for k, v in sorted(route_groups.items())],
                    "recent": list(reversed(requests[-20:]))},
            "providers": {**provider_summary(providers), "total_since_start": provider_total, "window_limit": self.providers.maxlen,
                          "groups": [{"provider": k[0], "source": k[1], **provider_summary(v)} for k, v in sorted(provider_groups.items())]},
        }


class ObservedSelector:
    """Transparent selector wrapper: records attempts, not clinical or gate scores."""
    def __init__(self, selector, metrics, source):
        self.selector, self.metrics, self.source = selector, metrics, source
        self.mode, self.name = selector.mode, selector.name

    def select(self, facts, evidence):
        if self.mode not in ("openai", "gemini"):
            return self.selector.select(facts, evidence)
        start = perf_counter()
        trace, outcome = None, "internal_error"
        try:
            result = self.selector.select(facts, evidence)
            trace = result.trace
            outcome = "selected"
            return result
        except ProviderError:
            outcome = "provider_error"
            raise
        finally:
            self.metrics.inference(self.mode, self.source, outcome, round((perf_counter() - start) * 1000), trace, self.name)
