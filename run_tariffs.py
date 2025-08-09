import argparse
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from dataweb_client import DataWebClient, DataWebError
from queries import MICROWAVE_BOM_HTS, DEFAULT_COUNTRIES_ISO_NUMERIC, normalize_hts_list
from wits_client import WITSClient, WITSClientError


def ensure_out_dir(path: str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def fetch_current_tariffs(client: DataWebClient, hts: List[str], countries: List[str]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for code in hts:
        for country in countries:
            try:
                resp = client.current_tariff_lookup(code, country)
            except DataWebError as e:
                records.append({
                    "hs_code": code,
                    "country": country,
                    "error": str(e),
                })
                continue
            item = {
                "hs_code": code,
                "country": country,
                "response": resp,
            }
            records.append(item)
    return records


def _extract_first_match(obj: Dict[str, Any], keys: List[str]) -> Optional[Any]:
    for k in keys:
        if k in obj and obj[k] not in (None, ""):
            return obj[k]
    # also try case-insensitive / variant keys
    lower = {k.lower(): v for k, v in obj.items()}
    for k in keys:
        key = k.lower()
        if key in lower and lower[key] not in (None, ""):
            return lower[key]
    # fuzzy: pick any key containing substring
    for k in list(obj.keys()):
        lk = k.lower()
        for target in keys:
            if target.lower() in lk and obj[k] not in (None, ""):
                return obj[k]
    return None


def flatten_current_tariff_records(records: List[Dict[str, Any]]) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for r in records:
        hs_code = r.get("hs_code")
        country = r.get("country")
        resp = r.get("response", {}) or {}
        err = r.get("error")
        # Prefer list-based responses (observed from API)
        if isinstance(resp, dict) and "list" in resp and isinstance(resp["list"], list):
            entries = resp["list"]
            if not entries:
                continue  # skip empty results
            for entry in entries:
                rate = _extract_first_match(entry, [
                    "dutyRate", "generalRate", "mfnRate", "adValoremRate", "adValorem",
                    "baseRate", "rate", "specialRate", "tariffRate",
                ])
                eff_from = _extract_first_match(entry, [
                    "effectiveFrom", "effectiveDate", "beginDate", "startDate",
                ])
                eff_to = _extract_first_match(entry, [
                    "effectiveTo", "expirationDate", "endDate",
                ])
                program = _extract_first_match(entry, [
                    "program", "tariffProgram", "specialProgram", "programCode",
                ])
                rows.append({
                    "hs_code": hs_code,
                    "country": country,
                    "rate": rate,
                    "program": program,
                    "effective_from": eff_from,
                    "effective_to": eff_to,
                    "error": err,
                })
            continue
        # DTO-style fallback (report endpoints)
        if not resp or "dto" not in resp:
            continue
        dto = resp.get("dto", {})
        details = dto.get("details") or dto
        rate = _extract_first_match(details, [
            "dutyRate", "adValorem", "rate", "baseRate",
        ])
        program = _extract_first_match(details, ["program", "tariffProgram"])
        eff_from = _extract_first_match(details, ["effectiveFrom", "effectiveDate"])
        eff_to = _extract_first_match(details, ["effectiveTo", "expirationDate"])
        rows.append({
            "hs_code": hs_code,
            "country": country,
            "rate": rate,
            "program": program,
            "effective_from": eff_from,
            "effective_to": eff_to,
            "error": err,
        })
    df = pd.DataFrame(rows)
    # keep only rows where we have a rate
    if not df.empty:
        df = df[df["rate"].notna()].reset_index(drop=True)
    return df


def weekly_expand(df: pd.DataFrame, start: datetime, end: datetime) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["week", "hs_code", "country", "rate"])    
    weekly_index = pd.date_range(start=start, end=end, freq="W-MON")
    out_frames: List[pd.DataFrame] = []
    for (hs, ctry), grp in df.groupby(["hs_code", "country"], dropna=False):
        if "effective_from" in grp.columns and grp["effective_from"].notna().any():
            tmp = grp.copy()
            tmp["effective_from"] = pd.to_datetime(tmp["effective_from"], errors="coerce")
            tmp = tmp.sort_values("effective_from")
            tmp = tmp.dropna(subset=["effective_from"])  # keep only dated rows
            if tmp.empty:
                continue
            ts = tmp.set_index("effective_from")["rate"].sort_index()
            tsw = ts.reindex(weekly_index, method="ffill")
            frame = pd.DataFrame({
                "week": weekly_index,
                "hs_code": hs,
                "country": ctry,
                "rate": tsw.values,
            })
            out_frames.append(frame)
        else:
            # Without dates we cannot build a weekly series reliably
            continue
    if not out_frames:
        return pd.DataFrame(columns=["week", "hs_code", "country", "rate"])    
    return pd.concat(out_frames, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="USITC DataWeb tariff pull for Microwave BOM")
    parser.add_argument("--mode", choices=["current", "weekly", "us_details", "global_hs6"], default="current")
    parser.add_argument("--start", type=str, default=None, help="YYYY-MM-DD for weekly mode start")
    parser.add_argument("--countries", type=str, default=",")
    parser.add_argument("--hts", type=str, default=",")
    parser.add_argument("--out", type=str, required=True)
    args = parser.parse_args()

    countries = [c.strip() for c in args.countries.split(",") if c.strip()] if args.countries.strip() else DEFAULT_COUNTRIES_ISO_NUMERIC
    hts = [h.strip() for h in args.hts.split(",") if h.strip()] if args.hts.strip() else MICROWAVE_BOM_HTS
    hts = normalize_hts_list(hts)

    out_dir = ensure_out_dir(args.out)

    client = DataWebClient()

    if args.mode == "current":
        records = fetch_current_tariffs(client, hts, countries)
        # Save raw
        (out_dir / "raw").mkdir(parents=True, exist_ok=True)
        for rec in records:
            fname = f"{rec['hs_code']}_{rec['country']}.json"
            with open(out_dir / "raw" / fname, "w") as f:
                json.dump(rec.get("response", rec), f, indent=2)
        df = flatten_current_tariff_records(records)
        df.to_csv(out_dir / "current_tariffs.csv", index=False)
        print(f"Saved current tariffs ({len(df)} rows) to {out_dir}")
        return

    if args.mode == "us_details":
        # Use currentTariffDetails (requires hts8); map from 6-digit by appending two zeros where needed
        year = client.current_tariff_year().get("year") or str(datetime.utcnow().year)
        rows: List[Dict[str, Any]] = []
        for code in hts:
            hts8 = (code if len(code) >= 8 else code + "00")[:8]
            try:
                rate, bed, eed = client.extract_mfn_rate_and_dates(year=year, hts8=hts8)
            except DataWebError:
                rate = bed = eed = None
            record = {
                "hs_code": code,
                "hs8": hts8,
                "country": "840",
                "year": year,
                "mfn_rate": rate,
                "effective_from": bed,
                "effective_to": eed,
            }
            # Enrich with per-program columns
            programs = client.extract_all_programs(year=year, hts8=hts8)
            for pid, obj in programs.items():
                record[f"prog_{pid}_code"] = obj.get("code")
                record[f"prog_{pid}_advr"] = obj.get("advr")
            rows.append(record)
        df = pd.DataFrame(rows)
        df.to_csv(out_dir / "us_details.csv", index=False)
        # Weekly shaping for US MFN only (program weekly could be added similarly if effective dates are exposed per program)
        df_week = df[df["mfn_rate"].notna()].copy()
        weekly = weekly_expand(df_week.rename(columns={"mfn_rate": "rate"}), start=datetime.strptime(args.start or "2025-01-01", "%Y-%m-%d"), end=datetime.utcnow())
        weekly.to_csv(out_dir / "us_weekly.csv", index=False)
        print(f"Saved US details ({len(df)}) and weekly ({len(weekly)}) to {out_dir}")
        return

    if args.mode == "global_hs6":
        # Use WITS/TRAINS (HS6) for the eight target reporters
        # Map ISO numeric to ISO3 for WITS
        iso_numeric_to_iso3 = {
            "840": "USA",
            "156": "CHN",
            "484": "MEX",
            "764": "THA",
            "158": "TWN",
            "458": "MYS",
            "704": "VNM",
            "356": "IND",
        }
        # Use provided countries list if present, else default eight
        selected = [c for c in countries if c in iso_numeric_to_iso3]
        if not selected:
            selected = list(iso_numeric_to_iso3.keys())
        # Normalize HTS to HS6
        hs6 = sorted({h[:6] for h in hts if len(h) >= 6})
        start_str = args.start or "2025-01-01"
        start = datetime.strptime(start_str, "%Y-%m-%d")
        end = datetime.utcnow()
        wits = WITSClient()
        all_rows: List[Dict[str, Any]] = []
        years = sorted({str(start.year), str(end.year)})
        for cnum in selected:
            iso3 = iso_numeric_to_iso3[cnum]
            for yr in years:
                try:
                    rows = wits.get_tariffs_hs6(iso3, yr, hs6)
                except WITSClientError as e:
                    rows = []
                for r in rows:
                    all_rows.append({
                        "reporter": iso3,
                        "country": cnum,
                        "hs6": r.get("hs6"),
                        "rate": r.get("rate"),
                        "effective_from": r.get("effective_from"),
                        "effective_to": r.get("effective_to"),
                    })
        df = pd.DataFrame(all_rows)
        (out_dir / "raw").mkdir(parents=True, exist_ok=True)
        df.to_csv(out_dir / "global_hs6_snapshot.csv", index=False)
        # Weekly shaping per reporter+hs6 using effective dates if present
        if not df.empty:
            df_nonnull = df[df["rate"].notna()].copy()
            weekly_frames: List[pd.DataFrame] = []
            for (iso3, hs), grp in df_nonnull.groupby(["reporter", "hs6"], dropna=False):
                tmp = grp.copy()
                tmp["effective_from"] = pd.to_datetime(tmp["effective_from"], errors="coerce")
                tmp = tmp.dropna(subset=["effective_from"]).sort_values("effective_from")
                if tmp.empty:
                    continue
                ts = tmp.set_index("effective_from")["rate"].sort_index()
                widx = pd.date_range(start=start, end=end, freq="W-MON")
                tsw = ts.reindex(widx, method="ffill")
                frame = pd.DataFrame({
                    "week": widx,
                    "reporter": iso3,
                    "hs6": hs,
                    "rate": tsw.values,
                })
                weekly_frames.append(frame)
            weekly_out = pd.concat(weekly_frames, ignore_index=True) if weekly_frames else pd.DataFrame(columns=["week","reporter","hs6","rate"]) 
        else:
            weekly_out = pd.DataFrame(columns=["week","reporter","hs6","rate"]) 
        weekly_out.to_csv(out_dir / "global_hs6_weekly.csv", index=False)
        print(f"Saved global HS6 snapshot ({len(df)}) and weekly ({len(weekly_out)}) to {out_dir}")
        return

    start_str = args.start or "2025-01-01"
    start = datetime.strptime(start_str, "%Y-%m-%d")
    end = datetime.utcnow()

    records = fetch_current_tariffs(client, hts, countries)
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    for rec in records:
        fname = f"{rec['hs_code']}_{rec['country']}.json"
        with open(out_dir / "raw" / fname, "w") as f:
            json.dump(rec.get("response", rec), f, indent=2)
    df_flat = flatten_current_tariff_records(records)
    weekly = weekly_expand(df_flat, start=start, end=end)
    weekly.to_csv(out_dir / "weekly_tariffs.csv", index=False)
    print(f"Saved weekly tariffs shaped dataset ({len(weekly)} rows) to {out_dir}")


if __name__ == "__main__":
    main() 