"""Download licensed, unadjusted US daily closes; never reads personal portfolio files.

Requires an API subscription explicitly permitting external public display.
Run from the repository root. Output: market-prices.json.
"""
import datetime as dt
import json
import math
import os
import pathlib
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

SYMBOLS = ["ADBE","ADP","BRK.B","CMCSA","CRM","CROX","ENSG","FLJP","GOOGL","KHC","META","MSFT","NICE","NVDA","OXY","PRDO","RDDT","SFM","SIRI","STZ","TSM","UBER","VOO","VRSN","VTV","VXUS"]
API_SYMBOLS = {"BRK.B": "BRK.B"}
START = "2024-07-01"
OUT = pathlib.Path("market-prices.json")
if os.environ.get("MARKET_DATA_PUBLIC_DISPLAY_AUTHORIZED") != "true":
    raise SystemExit("Public-display authorization has not been configured.")
key = os.environ.get("TWELVE_DATA_API_KEY", "").strip()
if not key:
    raise SystemExit("TWELVE_DATA_API_KEY is not configured.")
# Never include the current US trading day, even if an intraday bar is returned.
end = (dt.datetime.now(ZoneInfo("America/New_York")).date() - dt.timedelta(days=1)).isoformat()
old = {}
if OUT.exists():
    try:
        obj = json.loads(OUT.read_text(encoding="utf-8"))
        if obj.get("schema") == 1 and obj.get("adjustment") == "none" and obj.get("source") == "Twelve Data":
            old = obj.get("series", {})
    except (ValueError, OSError):
        pass
series = {}
errors = []
for i, symbol in enumerate(SYMBOLS):
    params = {"symbol": API_SYMBOLS.get(symbol, symbol), "interval":"1day", "start_date": START,
              "end_date":end, "adjust":"none", "outputsize":"5000", "format":"JSON"}
    request = urllib.request.Request("https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(params),
                                     headers={"Authorization": "apikey " + key, "User-Agent":"BDG-market-prices/1"})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            data = json.load(response)
        meta = data.get("meta", {})
        if data.get("status") == "error" or meta.get("currency") != "USD" or not isinstance(data.get("values"), list):
            raise ValueError("Invalid provider response")
        # Guard against wrong instrument and adjusted series when the metadata states it.
        if meta.get("symbol", "").replace("-", ".").replace("/", ".") != API_SYMBOLS.get(symbol, symbol):
            raise ValueError("Symbol mismatch")
        if meta.get("adjustment", "none") != "none":
            raise ValueError("Adjustment mismatch")
        result = {}
        for row in data["values"]:
            day = dt.date.fromisoformat(row["datetime"]).isoformat()
            close = float(row["close"])
            if START <= day <= end and math.isfinite(close) and close > 0:
                result[day] = close
        if not result:
            raise ValueError("No valid closes")
        # Retain earlier verified data if the provider returns a shorter interval.
        merged = {str(d): float(p) for d,p in old.get(symbol, []) if START <= str(d) <= end and math.isfinite(float(p)) and float(p)>0}
        merged.update(result)
        series[symbol] = [[day, price] for day, price in sorted(merged.items())]
        print(symbol, len(result), "closes")
    except Exception:
        errors.append(symbol)
        if symbol in old:
            series[symbol] = old[symbol]
        print(symbol, "unavailable; preserving prior valid values")
    if i + 1 < len(SYMBOLS):
        time.sleep(9)
if not series or len(errors) == len(SYMBOLS):
    raise SystemExit("No new data; existing file unchanged.")
payload = {"schema":1,"currency":"USD","adjustment":"none","source":"Twelve Data",
           "series":series}
temp = OUT.with_suffix(".tmp")
temp.write_text(json.dumps(payload, separators=(",",":"), allow_nan=False) + "\n", encoding="utf-8")
temp.replace(OUT)
print("Unavailable symbols:", ", ".join(errors) or "none")
