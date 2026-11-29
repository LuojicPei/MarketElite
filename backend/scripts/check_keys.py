"""Standalone connectivity checker for configured MarketElite API keys and public feeds."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date, timedelta
from typing import Any

import httpx

from app.core.config import Settings, get_settings

_REQUEST_ERRORS = (httpx.HTTPError, KeyError, IndexError, ValueError, OSError, asyncio.TimeoutError)
_PER_PROBE_TIMEOUT_S = 12.0
_MAX_PROBE_BYTES = 4 * 1024 * 1024  # 4 MiB safety cap prevents OOM on low-RAM VPS
CFTC_COT_PROBE_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"


async def _bounded_probe_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    max_bytes: int = _MAX_PROBE_BYTES,
) -> tuple[int, bytes]:
    """Stream GET response with a strict wall timeout and byte cap to prevent OOM."""

    async def _read() -> tuple[int, bytes]:
        async with client.stream("GET", url, params=params, headers=headers) as resp:
            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(
                        f"Response exceeded {max_bytes / (1024 * 1024):.2f} MiB safety cap"
                    )
                chunks.append(chunk)
            return resp.status_code, b"".join(chunks)

    return await asyncio.wait_for(_read(), timeout=_PER_PROBE_TIMEOUT_S)


async def _probe_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, Any, float]:
    """Execute bounded GET probe and parse JSON payload alongside elapsed seconds."""
    t0 = time.perf_counter()
    status_code, raw = await _bounded_probe_get(client, url, params=params, headers=headers)
    elapsed = time.perf_counter() - t0
    payload = json.loads(raw) if status_code == 200 else None
    return status_code, payload, elapsed


def _record(
    results: list[tuple[str, str, str]],
    name: str,
    status: str,
    detail: str,
) -> None:
    results.append((name, status, detail))
    print(f"[{status:^4}] {name:<24} | {detail}", flush=True)


async def check_all(
    *,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[tuple[str, str, str]]:
    """Run bounded connectivity probes against all configured MarketElite external feeds."""
    cfg = settings or get_settings()
    results: list[tuple[str, str, str]] = []
    print("\n=== MarketElite API Connectivity Report ===", flush=True)

    client_kwargs: dict[str, Any] = {"timeout": httpx.Timeout(10.0)}
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:
        # 1. Alpaca Paper Trading & Data
        if cfg.alpaca_api_key and cfg.alpaca_secret_key:
            try:
                base = (
                    "https://paper-api.alpaca.markets"
                    if cfg.alpaca_paper
                    else "https://api.alpaca.markets"
                )
                code, acct, elapsed = await _probe_json(
                    client,
                    f"{base}/v2/account",
                    headers={
                        "APCA-API-KEY-ID": cfg.alpaca_api_key,
                        "APCA-API-SECRET-KEY": cfg.alpaca_secret_key,
                    },
                )
                if code == 200:
                    _record(
                        results,
                        "Alpaca Account",
                        "OK",
                        f"status={acct.get('status')}, equity={acct.get('equity')} ({elapsed:.2f}s)",
                    )
                else:
                    _record(results, "Alpaca Account", "FAIL", f"HTTP {code}")
            except _REQUEST_ERRORS as exc:
                _record(results, "Alpaca Account", "FAIL", str(exc)[:100])
        else:
            _record(results, "Alpaca Account", "SKIP", "ALPACA_API_KEY / ALPACA_SECRET_KEY not set")

        # 2. FRED API
        if cfg.fred_api_key:
            try:
                code, body, elapsed = await _probe_json(
                    client,
                    "https://api.stlouisfed.org/fred/series/observations",
                    params={
                        "series_id": "DGS10",
                        "api_key": cfg.fred_api_key,
                        "file_type": "json",
                        "sort_order": "desc",
                        "limit": 1,
                    },
                )
                if code == 200:
                    obs = body.get("observations", [{}])[0]
                    _record(
                        results,
                        "FRED (DGS10)",
                        "OK",
                        f"latest={obs.get('date')} -> {obs.get('value')} ({elapsed:.2f}s)",
                    )
                else:
                    _record(results, "FRED (DGS10)", "FAIL", f"HTTP {code}")
            except _REQUEST_ERRORS as exc:
                _record(results, "FRED (DGS10)", "FAIL", str(exc)[:100])
        else:
            _record(results, "FRED API", "SKIP", "FRED_API_KEY not set")

        # 3. Finnhub
        if cfg.finnhub_api_key:
            try:
                code, body, elapsed = await _probe_json(
                    client,
                    "https://finnhub.io/api/v1/calendar/earnings",
                    params={
                        "from": date.today().isoformat(),
                        "to": (date.today() + timedelta(days=7)).isoformat(),
                        "token": cfg.finnhub_api_key,
                    },
                )
                if code == 200:
                    cnt = len(body.get("earningsCalendar", []))
                    _record(
                        results,
                        "Finnhub Earnings",
                        "OK",
                        f"{cnt} upcoming earnings in next 7d ({elapsed:.2f}s)",
                    )
                else:
                    _record(results, "Finnhub Earnings", "FAIL", f"HTTP {code}")
            except _REQUEST_ERRORS as exc:
                _record(results, "Finnhub Earnings", "FAIL", str(exc)[:100])
        else:
            _record(results, "Finnhub Earnings", "SKIP", "FINNHUB_API_KEY not set")

        # 4. FMP Economic Calendar
        if cfg.fmp_api_key:
            try:
                code, body, elapsed = await _probe_json(
                    client,
                    "https://financialmodelingprep.com/stable/economic-calendar",
                    params={
                        "from": date.today().isoformat(),
                        "to": (date.today() + timedelta(days=14)).isoformat(),
                        "apikey": cfg.fmp_api_key,
                    },
                )
                if code == 200 and isinstance(body, list):
                    _record(
                        results,
                        "FMP Calendar",
                        "OK",
                        f"{len(body)} events in next 14d ({elapsed:.2f}s)",
                    )
                elif code in (402, 403):
                    _record(
                        results,
                        "FMP Calendar",
                        "SKIP",
                        f"Plan gated (HTTP {code}); FRED macro calendar fallback active",
                    )
                else:
                    _record(results, "FMP Calendar", "FAIL", f"HTTP {code}")
            except _REQUEST_ERRORS as exc:
                _record(results, "FMP Calendar", "FAIL", str(exc)[:100])
        else:
            _record(results, "FMP Calendar", "SKIP", "FMP_API_KEY not set")

        # 5. Binance Vision (Keyless)
        try:
            code, body, elapsed = await _probe_json(
                client,
                "https://data-api.binance.vision/api/v3/ticker/price",
                params={"symbol": "BTCUSDT"},
            )
            if code == 200:
                _record(
                    results,
                    "Binance BTCUSDT",
                    "OK",
                    f"price={body.get('price')} ({elapsed:.2f}s)",
                )
            else:
                _record(results, "Binance BTCUSDT", "FAIL", f"HTTP {code}")
        except _REQUEST_ERRORS as exc:
            _record(results, "Binance BTCUSDT", "FAIL", str(exc)[:100])

        # 6. CFTC COT Socrata (Keyless; v2 /resource/ endpoint matching macro_feeds.py)
        try:
            code, _, elapsed = await _probe_json(
                client,
                CFTC_COT_PROBE_URL,
                params={"$limit": 1},
            )
            if code == 200:
                _record(
                    results,
                    "CFTC Socrata",
                    "OK",
                    f"Connected to public COT endpoint ({elapsed:.2f}s)",
                )
            else:
                _record(results, "CFTC Socrata", "FAIL", f"HTTP {code}")
        except _REQUEST_ERRORS as exc:
            _record(results, "CFTC Socrata", "FAIL", str(exc)[:100])

        # 7. SEC EDGAR (Keyless with User-Agent)
        try:
            code, body, elapsed = await _probe_json(
                client,
                "https://www.sec.gov/files/company_tickers.json",
                headers={"User-Agent": cfg.sec_edgar_user_agent},
            )
            if code == 200:
                _record(
                    results,
                    "SEC EDGAR",
                    "OK",
                    f"{len(body)} company CIK mappings ({elapsed:.2f}s)",
                )
            else:
                _record(results, "SEC EDGAR", "FAIL", f"HTTP {code}")
        except _REQUEST_ERRORS as exc:
            _record(results, "SEC EDGAR", "FAIL", str(exc)[:100])

        # 8. LLM Fast Tier Smoke Check
        if cfg.llm_fast_api_key:
            try:
                t0 = time.perf_counter()
                base = cfg.llm_fast_base_url.rstrip("/")
                r = await asyncio.wait_for(
                    client.post(
                        f"{base}/chat/completions",
                        headers={"Authorization": f"Bearer {cfg.llm_fast_api_key}"},
                        json={
                            "model": cfg.llm_fast_model,
                            "messages": [{"role": "user", "content": "Reply with OK only."}],
                            "max_tokens": 8,
                        },
                    ),
                    timeout=_PER_PROBE_TIMEOUT_S,
                )
                elapsed = time.perf_counter() - t0
                if r.status_code == 200:
                    content = r.json()["choices"][0]["message"]["content"].strip()
                    _record(
                        results,
                        f"LLM ({cfg.llm_fast_model})",
                        "OK",
                        f"reply={content!r} ({elapsed:.2f}s)",
                    )
                else:
                    _record(results, f"LLM ({cfg.llm_fast_model})", "FAIL", f"HTTP {r.status_code}")
            except _REQUEST_ERRORS as exc:
                _record(results, f"LLM ({cfg.llm_fast_model})", "FAIL", str(exc)[:100])
        else:
            _record(results, "LLM Fast Tier", "SKIP", "LLM_FAST_API_KEY not set")

    return results


if __name__ == "__main__":
    asyncio.run(check_all())
