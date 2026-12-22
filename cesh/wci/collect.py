"""Read-only Hyperliquid ingestion. REST batches are serialized per process."""
import json
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .imports import put_event
from .storage import db, now

URL = "https://api.hyperliquid.xyz/info"
ACCOUNT_ENDPOINTS = ("clearinghouseState", "spotClearinghouseState", "portfolio",
                     "openOrders", "historicalOrders", "userFunding")
_lock = threading.Lock()
_next_request = 0.0


def info(parameters, reserved_weight):
    global _next_request
    request = Request(URL, json.dumps(parameters).encode(), {"Content-Type": "application/json"})
    for attempt in range(3):
        with _lock:
            time.sleep(max(0, _next_request - time.monotonic()))
            _next_request = time.monotonic() + reserved_weight / 14
            try:
                with urlopen(request, timeout=20) as response:
                    payload, received = json.load(response), now()
                kind = parameters["type"]
                if kind in ("userFillsByTime", "historicalOrders", "userFunding") and isinstance(payload, list):
                    actual_weight = 20 + (len(payload) + 19) // 20
                    _next_request = time.monotonic() + actual_weight / 14
                return payload, received
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise
                retry_after = exc.headers.get("Retry-After", "")
                wait = min(120, int(retry_after)) if retry_after.isdecimal() else 2 ** (attempt + 1)
                _next_request = max(_next_request, time.monotonic() + wait)


def collect(address, endpoint="userFillsByTime", *, start=None):
    parameters = {"type": endpoint, "user": address}
    weight = 20
    if endpoint == "userFillsByTime":
        parameters.update(startTime=start if start is not None else now() - 30 * 86_400_000,
                          aggregateByTime=False)
        weight = 120
    elif endpoint == "userFunding":
        parameters["startTime"] = now() - 30 * 86_400_000
        weight = 45
    elif endpoint == "historicalOrders":
        weight = 120
    try:
        payload, received = info(parameters, weight)
        times = []
        note = "查询成功，历史覆盖尚未证实"
        status = "observed"
        with db() as connection:
            if endpoint == "userFillsByTime":
                if not isinstance(payload, list):
                    raise ValueError("成交返回格式错误")
                for fill in payload:
                    times.append(fill["time"])
                    put_event(connection, address, endpoint, f"{fill['coin']}:{fill['tid']}",
                              fill["time"], fill, received, "Hyperliquid REST", "observed")
                if len(payload) >= 2000:
                    status = "capped"
                    note = "达到单次查询上限，区间可能有缺口"
            else:
                if endpoint in ("userFunding", "historicalOrders") and isinstance(payload, list):
                    limit = 500 if endpoint == "userFunding" else 2000
                    if len(payload) >= limit:
                        status = "capped"
                        note = "达到接口单次返回上限，历史覆盖未知"
                put_event(connection, address, endpoint, received, received, payload, received,
                          "Hyperliquid REST", "snapshot")
            count = len(payload) if isinstance(payload, list) else None
            connection.execute(
                """INSERT INTO whale_data_quality
                   (address,endpoint,received_at,status,item_count,oldest_event,newest_event,note)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (address, endpoint, received, status, count, min(times, default=None),
                 max(times, default=None), note),
            )
        return {"endpoint": endpoint, "status": status, "count": count}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        message = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
        with db() as connection:
            connection.execute(
                """INSERT INTO whale_data_quality(address,endpoint,received_at,status,note)
                   VALUES(?,?,?,?,?)""", (address, endpoint, now(), "error", message),
            )
        return {"endpoint": endpoint, "status": "error", "error": message}
