import os
from typing import List, Dict, Any, Optional
import time
import requests

class WITSClientError(Exception):
    pass

class WITSClient:
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, timeout_seconds: int = 60) -> None:
        self.api_key = api_key or os.getenv("WITS_API_KEY")
        if not self.api_key:
            raise WITSClientError("WITS_API_KEY is required to use WITS/TRAINS endpoints.")
        self.base_url = (base_url or os.getenv("WITS_BASE_URL") or "https://wits.worldbank.org").rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

    def _get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}{path if path.startswith('/') else '/' + path}"
        params = {**params, "api_key": self.api_key}
        resp = self.session.get(url, params=params, timeout=self.timeout_seconds)
        if not resp.ok:
            raise WITSClientError(f"GET {url} failed: {resp.status_code} {resp.text[:300]}")
        return resp.json()

    def get_tariffs_hs6(self, reporter_iso3: str, year: str, hs6_list: List[str]) -> List[Dict[str, Any]]:
        """
        Placeholder for HS6 tariff fetch from UNCTAD TRAINS via WITS.
        Depending on access, one may use WITS custom query or bulk endpoints.
        Here we assume a hypothetical endpoint `/api/trains/tariffs` for clarity.
        """
        results: List[Dict[str, Any]] = []
        for code in hs6_list:
            params = {
                "reporter": reporter_iso3,
                "year": year,
                "hs6": code,
                "format": "json",
                "version": "latest",
            }
            # NOTE: Replace with actual WITS API path
            data = self._get("/api/trains/tariffs", params)
            # Normalize expected fields if present
            for item in data.get("items", []):
                results.append({
                    "reporter": reporter_iso3,
                    "year": year,
                    "hs6": code,
                    "rate": item.get("mfn") or item.get("applied") or item.get("dutyRate"),
                    "effective_from": item.get("effective_from"),
                    "effective_to": item.get("effective_to"),
                })
            time.sleep(0.2)
        return results 