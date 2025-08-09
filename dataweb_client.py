import os
import time
from typing import Any, Dict, List, Optional, Tuple, Union

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type


class DataWebError(Exception):
    pass


class DataWebClient:
    def __init__(self, token: Optional[str] = None, base_url: Optional[str] = None, timeout_seconds: int = 60) -> None:
        self.base_url = (base_url or os.getenv("DATAWEB_BASE_URL") or "https://datawebws.usitc.gov/dataweb").rstrip("/")
        self.token = token or os.getenv("DATAWEB_TOKEN")
        if not self.token:
            raise DataWebError("DATAWEB_TOKEN is required. Export DATAWEB_TOKEN or pass token to DataWebClient().")
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {self.token}",
        })
        self.timeout_seconds = timeout_seconds
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]

    def _url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return f"{self.base_url}{path if path.startswith('/') else '/' + path}"

    @retry(
        reraise=True,
        stop=stop_after_attempt(6),
        wait=wait_exponential(multiplier=1, min=1, max=60),
        retry=retry_if_exception_type((requests.RequestException, DataWebError)),
    )
    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Union[Dict[str, Any], List[Any]]:
        url = self._url(path)
        resp = self.session.get(url, params=params, timeout=self.timeout_seconds, verify=False)
        if resp.status_code == 503 or (resp.status_code == 500 and "data load" in resp.text.lower()):
            # DataWeb maintenance/data load window
            raise DataWebError(f"Service unavailable or in data load mode: {resp.status_code}")
        if not resp.ok:
            raise DataWebError(f"GET {url} failed: {resp.status_code} {resp.text[:300]}")
        try:
            return resp.json()
        except Exception:
            raise DataWebError(f"GET {url} returned non-JSON response")

    @retry(
        reraise=True,
        stop=stop_after_attempt(6),
        wait=wait_exponential(multiplier=1, min=1, max=60),
        retry=retry_if_exception_type((requests.RequestException, DataWebError)),
    )
    def post(self, path: str, json: Dict[str, Any]) -> Dict[str, Any]:
        url = self._url(path)
        resp = self.session.post(url, json=json, timeout=self.timeout_seconds, verify=False)
        if resp.status_code == 503 or (resp.status_code == 500 and "data load" in resp.text.lower()):
            raise DataWebError(f"Service unavailable or in data load mode: {resp.status_code}")
        if not resp.ok:
            raise DataWebError(f"POST {url} failed: {resp.status_code} {resp.text[:300]}")
        return resp.json()

    # Saved queries
    def list_saved_queries(self) -> Dict[str, Any]:
        return self.get("/api/v2/savedQuery/getAllSavedQueries")  # type: ignore[return-value]

    def run_report(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        return self.post("/api/v2/report2/runReport", request_data)

    # Tariff endpoints
    def current_tariff_year(self) -> Dict[str, Any]:
        return self.get("/api/v2/tariff/currentTariffYear")  # type: ignore[return-value]

    def current_tariff_details(self, year: str, hts8: str) -> Dict[str, Any]:
        return self.get("/api/v2/tariff/currentTariffDetails", params={"year": year, "hts8": hts8})  # type: ignore[return-value]

    def tariff_programs_lookup(self) -> Dict[str, Any]:
        return self.get("/api/v2/tariff/tariffProgramsLookup")  # type: ignore[return-value]

    def current_tariff_lookup(self, hs_code: str, country_iso_numeric: Optional[str] = None) -> Dict[str, Any]:
        payload = {
            "hsCode": hs_code,
        }
        if country_iso_numeric:
            payload["country"] = country_iso_numeric
        return self.post("/api/v2/tariff/currentTariffLookup", payload)

    def future_tariff_agreement_lookup(self, hs_code: str) -> Dict[str, Any]:
        payload = {"hsCode": hs_code}
        return self.post("/api/v2/tariff/futureTariffAgreementLookup", payload)

    # Programs & Countries
    def get_programs(self, hts8: str, year: str, country_code_value: str) -> List[Dict[str, Any]]:
        data = self.get("/api/v2/program/getPrograms", params={"hts8": hts8, "year": year, "countryCode": country_code_value})
        return data if isinstance(data, list) else []

    def get_programs_and_countries(self, hts8: str, year: str) -> List[Dict[str, Any]]:
        data = self.get("/api/v2/program/getProgramsAndCountries", params={"hts8": hts8, "year": year})
        return data if isinstance(data, list) else []

    def get_all_countries(self) -> Dict[str, Any]:
        return self.get("/api/v2/country/getAllCountries")  # type: ignore[return-value]

    # Convenience parsers
    def extract_mfn_rate_and_dates(self, year: str, hts8: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        data = self.current_tariff_details(year=year, hts8=hts8)
        rate: Optional[str] = None
        bed: Optional[str] = None
        eed: Optional[str] = None
        for section in data.get("sections", []) or []:
            if section.get("id") == "tariff_treatment":
                for ch in section.get("children") or []:
                    if ch.get("id") == "bed":
                        bed = ch.get("value") or (ch.get("values") or [None])[0]
                    if ch.get("id") == "eed":
                        eed = ch.get("value") or (ch.get("values") or [None])[0]
                    if ch.get("id") == "mfn":
                        for gg in ch.get("children") or []:
                            if gg.get("id") in ("adv_rate_comp", "ad_valorem_rate"):
                                rate = gg.get("value") or (gg.get("values") or [None])[0]
                        for gg in ch.get("children") or []:
                            if gg.get("id") == "mfn_text" and not rate:
                                rate = gg.get("value") or (gg.get("values") or [None])[0]
        return rate, bed, eed

    def extract_program_rates(self, year: str, hts8: str, eligible_codes: List[str]) -> Dict[str, Optional[str]]:
        """Return mapping {program_code: ad valorem_rate_str} for codes in eligible_codes.
        Matches by reading the 'tariff_program' section and locating 'status' text with code "X".
        """
        data = self.current_tariff_details(year=year, hts8=hts8)
        result: Dict[str, Optional[str]] = {}
        wanted = set(eligible_codes)
        for section in data.get("sections", []) or []:
            if section.get("id") == "tariff_program":
                for ch in section.get("children") or []:
                    status_code: Optional[str] = None
                    advr: Optional[str] = None
                    for gg in ch.get("children") or []:
                        gid = gg.get("id")
                        if gid == "status":
                            text = (gg.get("value") or "") + " " + " ".join(gg.get("values") or [])
                            if "code \"" in text:
                                try:
                                    status_code = text.split("code \"")[1].split("\"")[0]
                                except Exception:
                                    status_code = None
                        if gid in ("advr", "ad_valorem_rate", "adv_rate_comp"):
                            advr = gg.get("value") or (gg.get("values") or [None])[0]
                    if status_code and status_code in wanted:
                        result[status_code] = advr
        return result

    def extract_all_programs(self, year: str, hts8: str) -> Dict[str, Dict[str, Optional[str]]]:
        """Return mapping {program_id: {code, advr}} for all visible programs in tariff_program section."""
        data = self.current_tariff_details(year=year, hts8=hts8)
        out: Dict[str, Dict[str, Optional[str]]] = {}
        for section in data.get("sections", []) or []:
            if section.get("id") == "tariff_program":
                for ch in section.get("children") or []:
                    program_id = ch.get("id")
                    status_code: Optional[str] = None
                    advr: Optional[str] = None
                    for gg in ch.get("children") or []:
                        gid = gg.get("id")
                        if gid == "status":
                            text = (gg.get("value") or "") + " " + " ".join(gg.get("values") or [])
                            if "code \"" in text:
                                try:
                                    status_code = text.split("code \"")[1].split("\"")[0]
                                except Exception:
                                    status_code = None
                        if gid in ("advr", "ad_valorem_rate", "adv_rate_comp"):
                            advr = gg.get("value") or (gg.get("values") or [None])[0]
                    if program_id:
                        out[program_id] = {"code": status_code, "advr": advr}
        return out 