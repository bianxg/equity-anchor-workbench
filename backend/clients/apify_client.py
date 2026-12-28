"""Apify Cloud API v2 async client with automatic ~/.apify/auth.json credential discovery.

Supports:
- Priority token resolution: explicit APIFY_TOKEN > ~/.apify/auth.json (CLI v2 multi-profile & v1)
- Automatic OAuth refresh retry via `apify info` if auth.json token returns HTTP 401
- Async run-start + polling + dataset item retrieval with proxy support
- Free lightweight SEC EDGAR submissions filing-date checker for zero-cost L1 cache renewal
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from backend.config import Settings
from backend.models import ValuationRequestOptions
from backend.proxy_env import httpx_proxy_url

logger = logging.getLogger(__name__)

APIFY_API_BASE = "https://api.apify.com/v2"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
TERMINAL_RUN_STATUSES = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}
PERIODIC_FORMS = {"10-K", "10-Q", "20-F", "10-K/A", "10-Q/A", "20-F/A"}


class ApifyClientError(RuntimeError):
    """Raised when an Apify Cloud API request fails or times out."""


@dataclass
class ApifyAuthInfo:
    token: str | None
    source: str
    username: str | None = None
    auth_method: str | None = None
    expires_at: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.token)


def resolve_apify_auth(settings: Settings) -> ApifyAuthInfo:
    """Resolve Apify token from env var or local `apify login` ~/.apify/auth.json."""
    if settings.apify_token and settings.apify_token.strip():
        return ApifyAuthInfo(
            token=settings.apify_token.strip(),
            source="env:APIFY_TOKEN",
        )

    auth_path: Path = settings.apify_auth_path.expanduser()
    if not auth_path.exists():
        return ApifyAuthInfo(token=None, source="missing")

    try:
        raw = json.loads(auth_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse %s: %s", auth_path, exc)
        return ApifyAuthInfo(token=None, source="auth_json_parse_error")

    # Apify CLI v2 multi-profile format
    if isinstance(raw, dict) and isinstance(raw.get("profiles"), dict):
        profiles = raw["profiles"]
        active = raw.get("activeProfile")
        prof = profiles.get(active) if active else None
        if not isinstance(prof, dict) and profiles:
            prof = next((v for v in profiles.values() if isinstance(v, dict) and v.get("token")), None)
        if isinstance(prof, dict) and prof.get("token"):
            return ApifyAuthInfo(
                token=str(prof["token"]).strip(),
                source=f"apify_cli:{auth_path}",
                username=prof.get("username"),
                auth_method=prof.get("authMethod"),
                expires_at=prof.get("expiresAt"),
            )

    # Legacy Apify CLI v1 format
    if isinstance(raw, dict) and raw.get("token"):
        return ApifyAuthInfo(
            token=str(raw["token"]).strip(),
            source=f"apify_cli_v1:{auth_path}",
            username=raw.get("username"),
        )

    return ApifyAuthInfo(token=None, source="auth_json_no_token")


async def _try_refresh_apify_cli_auth() -> bool:
    """Invoke `apify info` once so Apify CLI refreshes an expired OAuth session."""
    apify_bin = shutil.which("apify")
    if not apify_bin:
        return False
    try:
        proc = await asyncio.create_subprocess_exec(
            apify_bin,
            "info",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=20.0)
        return proc.returncode == 0
    except Exception as exc:
        logger.warning("`apify info` OAuth refresh attempt failed: %s", exc)
        return False


class ApifyActorClient:
    """Async Apify Cloud API v2 client for the twin SEC research actors."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def auth_info(self) -> ApifyAuthInfo:
        return resolve_apify_auth(self.settings)

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            kwargs: dict[str, Any] = {
                "timeout": 45.0,
                "follow_redirects": True,
            }
            if self._transport is not None:
                kwargs["transport"] = self._transport
            else:
                proxy = httpx_proxy_url()
                if proxy:
                    kwargs["proxy"] = proxy
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        allow_oauth_refresh: bool = True,
    ) -> Any:
        auth = self.auth_info()
        if not auth.token:
            raise ApifyClientError(
                "未检测到 Apify 凭证：请先运行 `apify login` 或在 `.env` 中配置 `APIFY_TOKEN`。"
            )

        url = f"{APIFY_API_BASE}{path}"
        headers = {
            "Authorization": f"Bearer {auth.token}",
            "Accept": "application/json",
        }
        client = self._get_client()
        resp = await client.request(method, url, headers=headers, json=json_body, params=params)
        if resp.status_code == 401 and allow_oauth_refresh and auth.source.startswith("apify_cli"):
            logger.info("Apify returned 401; attempting OAuth refresh via `apify info`...")
            if await _try_refresh_apify_cli_auth():
                return await self._request_json(
                    method,
                    path,
                    json_body=json_body,
                    params=params,
                    allow_oauth_refresh=False,
                )
        if resp.status_code >= 400:
            snippet = resp.text[:400]
            raise ApifyClientError(f"Apify API {method} {path} failed ({resp.status_code}): {snippet}")
        return resp.json()

    async def run_actor_items(
        self,
        actor_id: str,
        run_input: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Start an Apify Actor run, poll to completion, and return `(items, run_meta)`."""
        t0 = time.monotonic()
        actor_slug = actor_id.replace("/", "~")
        start_resp = await self._request_json(
            "POST",
            f"/acts/{actor_slug}/runs",
            json_body=run_input,
        )
        run_data = start_resp.get("data") if isinstance(start_resp, dict) else None
        if not isinstance(run_data, dict) or not run_data.get("id"):
            raise ApifyClientError(f"Unexpected Apify run start response for {actor_slug}: {start_resp}")

        run_id = str(run_data["id"])
        status = str(run_data.get("status") or "RUNNING")
        dataset_id = run_data.get("defaultDatasetId")

        deadline = t0 + float(self.settings.apify_timeout_seconds)
        poll_interval = 1.2
        while status not in TERMINAL_RUN_STATUSES:
            if time.monotonic() > deadline:
                raise ApifyClientError(
                    f"Apify actor {actor_slug} (run {run_id}) timed out after {self.settings.apify_timeout_seconds}s"
                )
            await asyncio.sleep(poll_interval)
            poll_interval = min(poll_interval * 1.25, 3.0)
            poll_resp = await self._request_json("GET", f"/actor-runs/{run_id}")
            run_data = poll_resp.get("data") or {}
            status = str(run_data.get("status") or "RUNNING")
            dataset_id = run_data.get("defaultDatasetId") or dataset_id

        duration_ms = int((time.monotonic() - t0) * 1000)
        if status != "SUCCEEDED":
            raise ApifyClientError(
                f"Apify actor {actor_slug} (run {run_id}) ended with status={status}: "
                f"{run_data.get('statusMessage', '')}"
            )
        if not dataset_id:
            raise ApifyClientError(f"Apify run {run_id} succeeded without defaultDatasetId.")

        items = await self._request_json(
            "GET",
            f"/datasets/{dataset_id}/items",
            params={"clean": "true", "format": "json"},
        )
        if not isinstance(items, list) or not items:
            raise ApifyClientError(f"Apify actor {actor_slug} (run {run_id}) returned empty dataset.")

        run_meta = {
            "actor_id": actor_slug,
            "run_id": run_id,
            "dataset_id": dataset_id,
            "status": status,
            "duration_ms": duration_ms,
            "compute_units": (run_data.get("stats") or {}).get("computeUnits"),
            "auth_source": self.auth_info().source,
            "username": self.auth_info().username,
        }
        return [it for it in items if isinstance(it, dict)], run_meta

    async def run_actor_single_item(
        self,
        actor_id: str,
        run_input: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Start an Apify Actor run, poll to completion, and return `(first_item, run_meta)`."""
        items, run_meta = await self.run_actor_items(actor_id, run_input)
        if not items:
            raise ApifyClientError(
                f"Apify actor {run_meta['actor_id']} (run {run_meta['run_id']}) returned no object items."
            )
        return items[0], run_meta

    async def run_forensic_screener(
        self,
        ticker: str,
        *,
        quarters_lookback: int = 16,
        include_peer_benchmarks: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Invoke `galore_star~sec-forensic-screener` via Apify Cloud API."""
        sym = ticker.strip().upper()
        payload = {
            "tickers": [sym],
            "quartersLookback": quarters_lookback,
            "includeQuarterlySeries": True,
            "includePeerBenchmarks": include_peer_benchmarks,
            "allowForeign20F": True,
            "userAgent": self.settings.sec_user_agent,
        }
        return await self.run_actor_single_item(self.settings.apify_forensic_actor_id, payload)

    async def run_valuation_engine(
        self,
        ticker: str,
        *,
        forensic_report: dict[str, Any] | None = None,
        options: ValuationRequestOptions | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Invoke `galore_star~sec-reverse-dcf-valuation` via Apify Cloud API."""
        sym = ticker.strip().upper()
        opts = options or ValuationRequestOptions()
        payload: dict[str, Any] = {
            "tickers": [sym],
            "autoFetchMarketData": True,
            "sbcTreatment": opts.sbc_treatment,
            "capexBasis": opts.capex_basis,
            "terminalMethod": opts.terminal_method,
            "allowForeign20F": True,
            "includeSensitivityMatrix": True,
            "includeHistoricalSeries": True,
            "quartersLookback": 24,
            "annualLookback": 7,
            "userAgent": self.settings.sec_user_agent,
        }
        if opts.global_wacc is not None:
            payload["globalWacc"] = opts.global_wacc
        if opts.exit_multiple_override is not None:
            payload["exitMultipleOverride"] = opts.exit_multiple_override
        if forensic_report:
            payload["forensicReports"] = {
                sym: {
                    "final_quality_score": forensic_report.get("final_quality_score"),
                    "quality_grade": forensic_report.get("quality_grade"),
                    "piotroski_f_score": forensic_report.get("piotroski_f_score"),
                    "beneish_risk_level": forensic_report.get("beneish_risk_level"),
                    "altman_zone": forensic_report.get("altman_zone"),
                    "red_flag_count": forensic_report.get("red_flag_count"),
                    "veto_triggered": forensic_report.get("veto_triggered"),
                }
            }
        return await self.run_actor_single_item(self.settings.apify_valuation_actor_id, payload)

    async def run_earnings_transcripts(
        self,
        ticker: str,
        *,
        quarters: int = 2,
        output_mode: str = "slices_only",
        max_tokens: int = 5000,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Invoke `galore_star~sec-earnings-call-transcripts` via Apify Cloud API.

        Returns `(sorted_quarter_items, run_meta)` ordered newest-first (preferring
        non-empty coverage when multiple quarters are returned for QoQ diff).
        """
        sym = ticker.strip().upper()
        q_count = max(1, min(int(quarters), 4))
        tok_budget = max(1000, min(int(max_tokens), 24000))
        payload: dict[str, Any] = {
            "tickers": [sym],
            "quarters": q_count,
            "outputMode": output_mode,
            "maxTokens": tok_budget,
            "includeSecPressRelease": True,
            "includeSecAlignment": True,
            "includeQoqDiff": q_count >= 2,
            "stripSafeHarbor": True,
            "sourceStrategy": "auto_multi_source",
            "userAgent": self.settings.sec_user_agent,
        }
        if self.settings.fmp_api_key and self.settings.fmp_api_key.strip():
            payload["fmpApiKey"] = self.settings.fmp_api_key.strip()
        if self.settings.api_ninjas_api_key and self.settings.api_ninjas_api_key.strip():
            payload["apiNinjasApiKey"] = self.settings.api_ninjas_api_key.strip()
        if self.settings.finnhub_api_key and self.settings.finnhub_api_key.strip():
            payload["finnhubApiKey"] = self.settings.finnhub_api_key.strip()

        items, run_meta = await self.run_actor_items(self.settings.apify_transcript_actor_id, payload)
        if not items:
            raise ApifyClientError(
                f"Apify actor {run_meta['actor_id']} (run {run_meta['run_id']}) returned no transcript items."
            )

        def _item_rank(it: dict[str, Any]) -> tuple[int, int, int, str]:
            cov = str(it.get("coverage_level") or "not_found")
            has_content = 1 if cov in ("full_transcript", "prepared_remarks_only", "press_release_only") else 0
            fy = int(it.get("fiscal_year") or 0)
            qn = int(it.get("quarter_number") or 0)
            dt_str = str(it.get("call_date") or it.get("period_end") or it.get("filing_date") or "")
            return (has_content, fy, qn, dt_str)

        sorted_items = sorted(items, key=_item_rank, reverse=True)
        run_meta["items_returned"] = len(sorted_items)
        return sorted_items, run_meta

    async def check_sec_latest_filing_date(self, cik: str) -> str | None:
        """Free lightweight check against SEC EDGAR submissions to detect new periodic filings."""
        digits = "".join(ch for ch in str(cik) if ch.isdigit()).zfill(10)
        if not digits or digits == "0000000000":
            return None
        url = SEC_SUBMISSIONS_URL.format(cik=digits)
        headers = {
            "User-Agent": self.settings.sec_user_agent,
            "Accept": "application/json",
        }
        try:
            client = self._get_client()
            resp = await client.get(url, headers=headers, timeout=12.0)
            if resp.status_code != 200:
                return None
            data = resp.json()
            recent = (data.get("filings") or {}).get("recent") or {}
            forms = recent.get("form") or []
            dates = recent.get("filingDate") or []
            latest: str | None = None
            for form, fdate in zip(forms, dates):
                if str(form).upper() in PERIODIC_FORMS and fdate:
                    d_str = str(fdate)[:10]
                    if latest is None or d_str > latest:
                        latest = d_str
            return latest
        except Exception as exc:
            logger.debug("SEC filing revalidation skipped for CIK %s: %s", digits, exc)
            return None
