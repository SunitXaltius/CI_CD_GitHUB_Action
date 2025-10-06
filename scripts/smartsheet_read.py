#!/usr/bin/env python3
import argparse
import csv
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

import requests

PUBLISHED_CSV_PATTERNS = [
    # e.g. https://app.smartsheet.com/dashboards/..., not directly; we target published sheet/CSV links
    r"https?://(?:www\.)?smartsheet\.com/b/publish\?EQBCT=[A-Za-z0-9]+",  # published sheet
    r"https?://(?:www\.)?smartsheet\.com/b/publish\?.*format=csv.*",       # explicit CSV format
    r"https?://(?:app\.)?smartsheet\.com/sheets/[^?]+\?format=csv.*",      # sometimes CSV via param
]

SHEET_URL_PATTERNS = [
    # Typical sheet URL patterns that contain a sheet ID
    r"https?://(?:app\.)?smartsheet\.com/sheets/(\d+)",
    r"https?://(?:app\.)?smartsheet\.com/sheets/home\?sheetId=(\d+)",
    r"https?://(?:app\.)?smartsheet\.com/b/home?[^#]*#(?:/)?sheet/(\d+)",
]

API_BASE = "https://api.smartsheet.com/2.0"

@dataclass
class SmartsheetRow:
    id: int
    cells: List[Dict[str, Any]]


def is_published_csv_url(url: str) -> bool:
    return any(re.match(p, url) for p in PUBLISHED_CSV_PATTERNS)


def try_extract_sheet_id(url: str) -> Optional[str]:
    for p in SHEET_URL_PATTERNS:
        m = re.match(p, url)
        if m:
            return m.group(1)
    # Some links embed a sheetId query param
    m = re.search(r"[?&]sheetId=(\d+)", url)
    if m:
        return m.group(1)
    return None


def fetch_csv(url: str, timeout: int = 30) -> List[Dict[str, str]]:
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    content = resp.content.decode("utf-8", errors="replace")
    reader = csv.DictReader(content.splitlines())
    return list(reader)


def fetch_sheet_via_api(sheet_id: str, access_token: str, timeout: int = 30) -> Dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }
    # Include row numbers and column info for easier mapping
    params = {
        "include": "rowNumbers,columns",
    }
    resp = requests.get(f"{API_BASE}/sheets/{sheet_id}", headers=headers, params=params, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def sheet_to_rows(sheet: Dict[str, Any]) -> List[Dict[str, Any]]:
    columns = sheet.get("columns", [])
    column_id_to_title = {c["id"]: c.get("title") for c in columns}

    normalized: List[Dict[str, Any]] = []
    for row in sheet.get("rows", []):
        row_out: Dict[str, Any] = {"rowId": row.get("id"), "rowNumber": row.get("rowNumber")}
        for cell in row.get("cells", []):
            col_title = column_id_to_title.get(cell.get("columnId"), str(cell.get("columnId")))
            value = cell.get("displayValue") if cell.get("displayValue") is not None else cell.get("value")
            row_out[col_title] = value
        normalized.append(row_out)
    return normalized


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read Smartsheet data from a URL")
    parser.add_argument("url", help="Smartsheet Sheet URL or published CSV URL")
    parser.add_argument("--as", dest="output_format", choices=["json", "csv"], default="json",
                        help="Output format: json or csv (default: json)")
    parser.add_argument("--token", dest="token", default=os.getenv("SMARTSHEET_ACCESS_TOKEN"),
                        help="Smartsheet API access token (defaults to SMARTSHEET_ACCESS_TOKEN env)")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout seconds (default 30)")
    return parser.parse_args(argv)


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    url = args.url

    if is_published_csv_url(url) or ("format=csv" in url.lower()):
        rows = fetch_csv(url, timeout=args.timeout)
        if args.output_format == "json":
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        else:
            writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0].keys()) if rows else [])
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        return 0

    sheet_id = try_extract_sheet_id(url)
    if not sheet_id:
        print("Could not extract Smartsheet sheet ID from URL. If it is a published CSV, pass that URL.", file=sys.stderr)
        return 2

    token = args.token
    if not token:
        print("Missing Smartsheet API token. Set SMARTSHEET_ACCESS_TOKEN or pass --token.", file=sys.stderr)
        return 2

    sheet = fetch_sheet_via_api(sheet_id, token, timeout=args.timeout)
    data_rows = sheet_to_rows(sheet)

    if args.output_format == "json":
        print(json.dumps(data_rows, indent=2, ensure_ascii=False))
    else:
        # Collect union of keys for CSV header
        header_keys: List[str] = []
        seen = set()
        for r in data_rows:
            for k in r.keys():
                if k not in seen:
                    seen.add(k)
                    header_keys.append(k)
        writer = csv.DictWriter(sys.stdout, fieldnames=header_keys)
        writer.writeheader()
        for r in data_rows:
            writer.writerow(r)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
