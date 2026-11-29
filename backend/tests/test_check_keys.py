"""Regression tests for scripts.check_keys bounded probe and CFTC v2 endpoint."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from scripts import check_keys


def test_cftc_probe_url_uses_v2_resource_not_unbounded_v3() -> None:
    assert "/resource/6dca-aqww.json" in check_keys.CFTC_COT_PROBE_URL
    assert "/api/v3/" not in check_keys.CFTC_COT_PROBE_URL


@pytest.mark.asyncio
async def test_bounded_probe_rejects_oversized_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 2048)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(ValueError, match="safety cap"):
            await check_keys._bounded_probe_get(
                client,
                "https://example.com/big",
                max_bytes=512,
            )


@pytest.mark.asyncio
async def test_check_all_uses_safe_cftc_resource_and_skips_unconfigured_keys() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_urls.append(url)
        if "binance.vision" in url:
            return httpx.Response(200, json={"price": "95000.00"})
        if "publicreporting.cftc.gov/resource/6dca-aqww.json" in url:
            assert request.url.params.get("$limit") == "1"
            return httpx.Response(200, json=[{"noncomm_positions_long_all": "100"}])
        if "sec.gov/files/company_tickers.json" in url:
            return httpx.Response(200, json={"0": {"ticker": "AAPL"}})
        raise AssertionError(f"Unexpected probe URL: {url}")

    cfg = Settings(
        alpaca_api_key="",
        alpaca_secret_key="",
        fred_api_key="",
        finnhub_api_key="",
        fmp_api_key="",
        llm_fast_api_key="",
    )
    results = await check_keys.check_all(
        settings=cfg,
        transport=httpx.MockTransport(handler),
    )

    by_name = {name: status for name, status, _ in results}
    assert by_name["Binance BTCUSDT"] == "OK"
    assert by_name["CFTC Socrata"] == "OK"
    assert by_name["SEC EDGAR"] == "OK"
    assert by_name["LLM Fast Tier"] == "SKIP"
    assert any("publicreporting.cftc.gov/resource/6dca-aqww.json" in u for u in seen_urls)
    assert not any("cftc.gov/api/v3/" in u for u in seen_urls)
