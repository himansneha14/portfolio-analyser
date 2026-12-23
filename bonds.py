from datetime import date
from typing import Optional
from fastapi import APIRouter

router = APIRouter(prefix="/api/bonds", tags=["bonds"])

# Trade Republic–tradable Bond Universe (extend anytime with ISINs from your TR app)
# Prices are clean % of par (100.0 = par). Update `ref_price` or pass ?price=XX.XX to /analyze.
TR_BOND_UNIVERSE = [
    {
        "isin": "DE000BU2Z023",
        "name": "Germany Bund 2.20% 2034",
        "issuer": "Federal Republic of Germany",
        "type": "Government",
        "currency": "EUR",
        "coupon_pct": 2.20,
        "maturity": "2034-02-15",
        "freq": 1,
        "rating": "AAA",
        "ref_price": 98.50,
    },
    {
        "isin": "DE0001102580",
        "name": "Germany Bund 0.00% 2032",
        "issuer": "Federal Republic of Germany",
        "type": "Government",
        "currency": "EUR",
        "coupon_pct": 0.00,
        "maturity": "2032-02-15",
        "freq": 1,
        "rating": "AAA",
        "ref_price": 86.20,
    },
    {
        "isin": "FR001400H7V7",
        "name": "France OAT 3.00% 2033",
        "issuer": "Republic of France",
        "type": "Government",
        "currency": "EUR",
        "coupon_pct": 3.00,
        "maturity": "2033-05-25",
        "freq": 1,
        "rating": "AA-",
        "ref_price": 99.10,
    },
    {
        "isin": "IT0005560948",
        "name": "Italy BTP 4.20% 2034",
        "issuer": "Republic of Italy",
        "type": "Government",
        "currency": "EUR",
        "coupon_pct": 4.20,
        "maturity": "2034-03-01",
        "freq": 2,
        "rating": "BBB",
        "ref_price": 103.80,
    },
    {
        "isin": "US91282CJJ18",
        "name": "US Treasury 4.50% 2033",
        "issuer": "US Department of the Treasury",
        "type": "Government",
        "currency": "USD",
        "coupon_pct": 4.50,
        "maturity": "2033-11-15",
        "freq": 2,
        "rating": "AA+",
        "ref_price": 98.40,
    },
    {
        "isin": "XS2589723180",
        "name": "Volkswagen Leasing 4.00% 2029",
        "issuer": "Volkswagen Leasing GmbH",
        "type": "Corporate",
        "currency": "EUR",
        "coupon_pct": 4.00,
        "maturity": "2029-04-11",
        "freq": 1,
        "rating": "BBB+",
        "ref_price": 101.20,
    },
    {
        "isin": "DE000A3514Q0",
        "name": "Mercedes-Benz Int. Finance 3.50% 2030",
        "issuer": "Mercedes-Benz",
        "type": "Corporate",
        "currency": "EUR",
        "coupon_pct": 3.50,
        "maturity": "2030-05-30",
        "freq": 1,
        "rating": "A",
        "ref_price": 100.40,
    },
]

# Live-quoted Bond ETFs on Trade Republic (prices pulled directly from yfinance via apiBackend)
TR_BOND_ETFS = {
    "AGGH.DE": {"name": "iShares Core Global Aggregate Bond", "type": "Global Bond ETF", "isin": "IE00BDBRDM35"},
    "EUNA.DE": {"name": "iShares Core Global Govt Bond", "type": "Govt Bond ETF", "isin": "IE00B3F81K65"},
    "IB01.L":  {"name": "iShares $ Treasury Bond 0-1yr (Acc)", "type": "Short US Treasury ETF", "isin": "IE00BGSF1X88"},
    "XEON.DE": {"name": "Xtrackers II EUR Overnight Rate Swap", "type": "EUR Money Market ETF", "isin": "LU0290358497"},
}


def _calculate_bond_metrics(
    price_pct: float,
    coupon_pct: float,
    maturity_str: str,
    freq: int = 1,
    face: float = 100.0,
) -> dict:
    """Computes YTM (via bisection), Current Yield, Macaulay & Modified Duration, and Convexity."""
    mat_date = date.fromisoformat(maturity_str)
    today = date.today()
    years_to_mat = (mat_date - today).days / 365.25
    if years_to_mat <= 0:
        return {"matured": True, "years_to_maturity": 0.0}

    n_periods = max(1, int(round(years_to_mat * freq)))
    coupon = (coupon_pct / 100.0) * face / freq
    price = (price_pct / 100.0) * face

    def bond_pv(y: float) -> float:
        r = y / freq
        if abs(r) < 1e-10:
            return coupon * n_periods + face
        pv_coupons = sum(coupon / ((1 + r) ** t) for t in range(1, n_periods + 1))
        pv_face = face / ((1 + r) ** n_periods)
        return pv_coupons + pv_face

    # Solve YTM with bisection (guaranteed convergence, zero external deps)
    lo, hi = -0.05, 0.40
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if bond_pv(mid) > price:
            lo = mid
        else:
            hi = mid
    ytm = (lo + hi) / 2.0

    # Macaulay Duration, Modified Duration & Convexity
    r = ytm / freq
    pv_total = bond_pv(ytm)
    mac_num = sum((t / freq) * (coupon / ((1 + r) ** t)) for t in range(1, n_periods + 1))
    mac_num += (n_periods / freq) * (face / ((1 + r) ** n_periods))
    mac_duration = mac_num / pv_total
    mod_duration = mac_duration / (1 + r)

    conv_num = sum(
        (t * (t + 1) / (freq ** 2)) * (coupon / ((1 + r) ** (t + 2)))
        for t in range(1, n_periods + 1)
    )
    conv_num += (n_periods * (n_periods + 1) / (freq ** 2)) * (face / ((1 + r) ** (n_periods + 2)))
    convexity = conv_num / pv_total

    current_yield = ((coupon_pct / 100.0) * face / price) * 100.0 if price > 0 else 0.0

    # Estimate price impact of a +1% (+100 bps) interest-rate hike
    rate_shock_100bps_pct = (-mod_duration * 0.01 + 0.5 * convexity * (0.01 ** 2)) * 100.0

    return {
        "matured": False,
        "price_pct": round(price_pct, 2),
        "years_to_maturity": round(years_to_mat, 2),
        "ytm_pct": round(ytm * 100, 2),
        "current_yield_pct": round(current_yield, 2),
        "macaulay_duration": round(mac_duration, 2),
        "modified_duration": round(mod_duration, 2),
        "convexity": round(convexity, 2),
        "price_impact_plus_1pct_rate": round(rate_shock_100bps_pct, 2),
    }


@router.get("/search")
def search_bonds(q: str = "", bond_type: str = "", currency: str = ""):
    """Searches Trade Republic individual bonds (TR_BOND_UNIVERSE) and live Bond ETFs."""
    from apiBackend import get_live_quote  # Lazy import avoids circular imports

    query = q.strip().lower()
    b_type = bond_type.strip().lower()
    curr = currency.strip().upper()

    results = []
    for b in TR_BOND_UNIVERSE:
        if query and not (
            query in b["isin"].lower()
            or query in b["name"].lower()
            or query in b["issuer"].lower()
        ):
            continue
        if b_type and b["type"].lower() != b_type:
            continue
        if curr and b["currency"].upper() != curr:
            continue

        metrics = _calculate_bond_metrics(
            price_pct=b["ref_price"],
            coupon_pct=b["coupon_pct"],
            maturity_str=b["maturity"],
            freq=b["freq"],
        )
        results.append({**b, **metrics})

    results.sort(key=lambda x: x.get("ytm_pct", -99), reverse=True)

    # Include matching live-quoted Bond ETFs from yfinance
    etfs = []
    for ticker, meta in TR_BOND_ETFS.items():
        if query and not (
            query in ticker.lower()
            or query in meta["name"].lower()
            or query in meta["isin"].lower()
        ):
            continue
        quote = get_live_quote(ticker)
        etfs.append({"ticker": ticker, **meta, **quote})

    return {"ok": True, "bonds": results, "bond_etfs": etfs}


@router.get("/analyze")
def analyze_bond(
    isin: Optional[str] = None,
    price: Optional[float] = None,
    coupon: Optional[float] = None,
    maturity: Optional[str] = None,
    freq: int = 1,
):
    """
    Analyzes any Trade Republic bond by ISIN (from universe) OR custom parameters:
    e.g. /api/bonds/analyze?isin=DE000BU2Z023&price=97.80
    or   /api/bonds/analyze?price=99.10&coupon=3.25&maturity=2031-06-15&freq=1
    """
    from apiBackend import get_live_quote

    base = None
    if isin:
        clean_isin = isin.strip().upper()
        base = next((b for b in TR_BOND_UNIVERSE if b["isin"] == clean_isin), None)

    eff_price = price if price is not None else (base["ref_price"] if base else None)
    eff_coupon = coupon if coupon is not None else (base["coupon_pct"] if base else None)
    eff_maturity = maturity or (base["maturity"] if base else None)
    eff_freq = freq if (not base or price is not None) else base["freq"]

    if eff_price is None or eff_coupon is None or not eff_maturity:
        return {
            "ok": False,
            "error": (
                "Provide either a known `isin` from TR_BOND_UNIVERSE, "
                "or pass `price`, `coupon`, and `maturity` (YYYY-MM-DD)."
            ),
        }

    try:
        metrics = _calculate_bond_metrics(
            price_pct=float(eff_price),
            coupon_pct=float(eff_coupon),
            maturity_str=eff_maturity,
            freq=int(eff_freq),
        )
        # Benchmark: live 10Y US Treasury yield (^TNX) for context
        us10y = get_live_quote("^TNX").get("price")
        return {
            "ok": True,
            "isin": isin.upper() if isin else None,
            "name": base["name"] if base else f"Custom Bond {eff_coupon}% {eff_maturity[:4]}",
            "issuer": base["issuer"] if base else "Custom",
            "rating": base["rating"] if base else "N/A",
            "currency": base["currency"] if base else "EUR",
            "coupon_pct": eff_coupon,
            "maturity": eff_maturity,
            "benchmark_us10y_pct": us10y,
            **metrics,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
