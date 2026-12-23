import time
from typing import Dict, Any, Optional

import pandas as pd
import requests
from fastapi import APIRouter
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

router = APIRouter(prefix="/api/india", tags=["india"])

# Resilient HTTP session with retries & explicit timeouts
def _build_session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    })
    return session


_session = _build_session()
AMFI_NAV_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
MFAPI_SCHEME_URL = "https://api.mfapi.in/mf/{scheme_code}"

# Simple in-memory cache for AMFI scheme codes (12-hour TTL)
_schemes_cache: Dict[str, Any] = {"ts": 0.0, "data": {}}
_CACHE_TTL_SEC = 12 * 3600


def _get_all_schemes() -> Dict[str, str]:
    """Fetches and caches {scheme_code: scheme_name} from AMFI portal."""
    now = time.time()
    if _schemes_cache["data"] and (now - _schemes_cache["ts"] < _CACHE_TTL_SEC):
        return _schemes_cache["data"]

    resp = _session.get(AMFI_NAV_URL, timeout=(10, 30))
    resp.raise_for_status()

    schemes: Dict[str, str] = {}
    for line in resp.text.splitlines():
        parts = [p.strip() for p in line.split(";")]
        # Skip header/category lines; valid data rows have numeric scheme codes
        if len(parts) >= 6 and parts[0].isdigit():
            scheme_code = parts[0]
            scheme_name = parts[3]
            schemes[scheme_code] = scheme_name

    if schemes:
        _schemes_cache["data"] = schemes
        _schemes_cache["ts"] = now
    return schemes


# Curated NSE & Index quick-list (extend anytime)
INDIA_INDICES = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "SENSEX",
    "^NSEBANK": "NIFTY BANK",
}

POPULAR_NSE_STOCKS = [
    {"symbol": "RELIANCE.NS", "name": "Reliance Industries"},
    {"symbol": "TCS.NS", "name": "Tata Consultancy Services"},
    {"symbol": "INFY.NS", "name": "Infosys"},
    {"symbol": "HDFCBANK.NS", "name": "HDFC Bank"},
    {"symbol": "ICICIBANK.NS", "name": "ICICI Bank"},
    {"symbol": "ITC.NS", "name": "ITC Limited"},
    {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel"},
    {"symbol": "LT.NS", "name": "Larsen & Toubro"},
]


@router.get("/indices")
def get_india_indices():
    """Returns live NIFTY 50, SENSEX, and NIFTY BANK quotes plus EUR/INR FX rate."""
    from apiBackend import get_live_quote

    indices = {}
    for ticker, label in INDIA_INDICES.items():
        quote = get_live_quote(ticker)
        indices[ticker] = {"name": label, **quote}

    eur_inr = get_live_quote("EURINR=X").get("price")
    return {"ok": True, "eur_inr": eur_inr, "indices": indices}


@router.get("/stock/{symbol}")
def get_indian_stock(symbol: str):
    """
    Fetches an NSE stock quote in INR and EUR.
    Automatically appends .NS if the user passes a bare symbol like 'TCS' or 'INFY'.
    """
    from apiBackend import get_live_quote

    sym = symbol.strip().upper()
    if not sym.endswith((".NS", ".BO")) and not sym.startswith("^"):
        sym = f"{sym}.NS"

    quote = get_live_quote(sym)
    eur_inr = get_live_quote("EURINR=X").get("price") or 90.0
    price_inr = quote.get("price")
    price_eur = round(price_inr / eur_inr, 2) if price_inr is not None else None

    return {
        "ok": price_inr is not None,
        "ticker": sym,
        "currency": "INR",
        "price_inr": price_inr,
        "price_eur": price_eur,
        "change_pct": quote.get("change_pct"),
        "eur_inr": eur_inr,
    }


@router.get("/mf/search")
def search_indian_mutual_funds(q: str = "", limit: int = 20):
    """Searches AMFI mutual fund scheme codes & names (case-insensitive)."""
    try:
        query = q.strip().lower()
        all_schemes = _get_all_schemes()
        matches = []

        for code, name in all_schemes.items():
            if not query or query in name.lower() or query in code:
                matches.append({"scheme_code": code, "name": name})
                if len(matches) >= limit:
                    break

        return {"ok": True, "count": len(matches), "funds": matches}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/mf/{scheme_code}")
def get_indian_mutual_fund_nav(scheme_code: str, days: int = 365):
    """
    Returns latest NAV, EUR-converted NAV, historical series, and simple CAGR
    for an Indian mutual fund via its 6-digit AMFI scheme code.
    """
    from apiBackend import get_live_quote

    try:
        resp = _session.get(MFAPI_SCHEME_URL.format(scheme_code=scheme_code), timeout=(10, 30))
        resp.raise_for_status()
        payload = resp.json()

        raw_data = payload.get("data", [])
        meta = payload.get("meta", {})
        if not raw_data:
            return {"ok": False, "error": f"No NAV history found for scheme {scheme_code}"}

        df = pd.DataFrame(raw_data)
        df["nav"] = df["nav"].astype(float)
        df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")
        df = df.sort_values("date").tail(days)

        latest_nav_inr = float(df["nav"].iloc[-1])
        first_nav_inr = float(df["nav"].iloc[0])
        years = max((df["date"].iloc[-1] - df["date"].iloc[0]).days / 365.25, 0.01)
        cagr_pct = ((latest_nav_inr / first_nav_inr) ** (1 / years) - 1) * 100

        eur_inr = get_live_quote("EURINR=X").get("price") or 90.0

        points = [
            {"date": row["date"].strftime("%Y-%m-%d"), "nav": round(row["nav"], 4)}
            for _, row in df.iterrows()
        ]

        return {
            "ok": True,
            "scheme_code": scheme_code,
            "name": meta.get("scheme_name", scheme_code),
            "fund_house": meta.get("fund_house", ""),
            "nav_inr": round(latest_nav_inr, 4),
            "nav_eur": round(latest_nav_inr / eur_inr, 4),
            "eur_inr": eur_inr,
            "period_cagr_pct": round(cagr_pct, 2),
            "points": points,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
