import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter



router = APIRouter(prefix="/api/portfolio", tags=["analytics"])

BENCHMARKS = {
    "URTH": "MSCI World",
    "^GSPC": "S&P 500",
    "^NSEI": "NIFTY 50",
    "^GDAXI": "DAX",
}


def _fetch_close_series(tickers: list[str], period: str = "1y") -> pd.DataFrame:
    """Downloads aligned daily close prices for a list of tickers."""
    if not tickers:
        return pd.DataFrame()
    raw = yf.download(tickers, period=period, auto_adjust=True, progress=False)
    if raw is None or raw.empty:
        return pd.DataFrame()
    close = raw["Close"] if "Close" in raw else raw
    if isinstance(close, pd.Series):
        close = close.to_frame(name=tickers[0])
    return close.dropna(how="all").ffill().dropna()


def _xirr_simple(cashflows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """
    Computes annualized XIRR using Newton-Raphson.
    cashflows: list of (date, amount), where investments are negative and current value is positive.
    """
    if len(cashflows) < 2:
        return None
    t0 = cashflows[0][0]
    years = np.array([(d - t0).days / 365.25 for d, _ in cashflows], dtype=float)
    amounts = np.array([a for _, a in cashflows], dtype=float)

    if not (np.any(amounts < 0) and np.any(amounts > 0)):
        return None

    rate = 0.08
    for _ in range(100):
        denom = (1.0 + rate) ** years
        npv = np.sum(amounts / denom)
        d_npv = np.sum(-years * amounts / (denom * (1.0 + rate)))
        if abs(d_npv) < 1e-12:
            break
        new_rate = rate - npv / d_npv
        if abs(new_rate - rate) < 1e-7:
            return round(new_rate * 100.0, 2)
        rate = max(-0.95, min(new_rate, 10.0))
    return None


@router.get("/risk-benchmark")
def get_risk_and_benchmark(benchmark: str = "URTH", period: str = "1y", risk_free: float = 0.025):
    """
    Returns Max Drawdown, Sortino Ratio, VaR 95%, Alpha, Beta,
    and Base-100 cumulative return series vs. the chosen benchmark.
    """
    from apiBackend import portfolio_state, get_live_quote

    holdings = [
        (t, info)
        for t, info in portfolio_state.items()
        if not info.get("is_macro_only") and float(info.get("shares") or 0) > 0
    ]
    if not holdings:
        return {"ok": False, "error": "No active portfolio holdings with shares > 0."}

    tickers = [t for t, _ in holdings]
    bench = benchmark.upper() if benchmark.upper() in BENCHMARKS else "URTH"
    all_tickers = list(dict.fromkeys(tickers + [bench]))

    # Current weights (fallback to tr_net_value if live price missing)
    eur_usd = get_live_quote("EURUSD=X").get("price") or 1.08
    eur_gbp = get_live_quote("EURGBP=X").get("price") or 0.85
    eur_inr = get_live_quote("EURINR=X").get("price") or 90.0

    def to_eur(amount: float, currency: str) -> float:
        curr = (currency or "EUR").strip()
        up = curr.upper()
        if curr == "GBp" or up == "GBX":
            return (amount / 100.0) / eur_gbp
        if up == "GBP":
            return amount / eur_gbp
        if up == "USD":
            return amount / eur_usd
        if up == "INR":
            return amount / eur_inr
        return amount

    raw_values = {}
    for t, info in holdings:
        q = get_live_quote(t)
        p = to_eur(q["price"], q.get("currency", "EUR")) if q.get("price") else info.get("tr_price")
        shares = float(info.get("shares") or 0)
        raw_values[t] = (p * shares) if (p and shares > 0) else float(info.get("tr_net_value") or 0.0)

    total_val = sum(raw_values.values())
    if total_val <= 0:
        return {"ok": False, "error": "Portfolio total value is 0."}

    close_df = _fetch_close_series(all_tickers, period=period)
    valid_tickers = [t for t in tickers if t in close_df.columns]
    if not valid_tickers or bench not in close_df.columns:
        return {"ok": False, "error": "Not enough historical price data from Yahoo Finance."}

    returns = close_df[valid_tickers].pct_change().dropna()
    bench_ret = close_df[bench].pct_change().reindex(returns.index).fillna(0.0)

    # Re-normalize weights over tickers that have valid history
    w_sum = sum(raw_values[t] for t in valid_tickers)
    weights = np.array([raw_values[t] / w_sum for t in valid_tickers])

    port_ret = returns.dot(weights)

    # Base-100 cumulative curves
    port_cum = (1.0 + port_ret).cumprod() * 100.0
    bench_cum = (1.0 + bench_ret).cumprod() * 100.0

    # Risk Metrics
    running_max = port_cum.cummax()
    drawdown = (port_cum / running_max) - 1.0
    max_drawdown_pct = float(drawdown.min() * 100.0)

    ann_factor = 252.0
    ann_return = float(port_ret.mean() * ann_factor)
    ann_vol = float(port_ret.std() * np.sqrt(ann_factor))

    downside = port_ret[port_ret < 0]
    downside_std = float(downside.std() * np.sqrt(ann_factor)) if len(downside) > 1 else ann_vol
    sortino = (ann_return - risk_free) / downside_std if downside_std > 0 else 0.0
    sharpe = (ann_return - risk_free) / ann_vol if ann_vol > 0 else 0.0

    # Daily Value at Risk (95% historical)
    var_95_pct = float(np.percentile(port_ret, 5) * 100.0)
    var_95_eur = float(total_val * (var_95_pct / 100.0))

    # Beta & Annualized Alpha vs Benchmark
    cov = np.cov(port_ret, bench_ret)[0, 1]
    bench_var = np.var(bench_ret)
    beta = float(cov / bench_var) if bench_var > 0 else 1.0
    bench_ann_ret = float(bench_ret.mean() * ann_factor)
    alpha_pct = float((ann_return - (risk_free + beta * (bench_ann_ret - risk_free))) * 100.0)

    series = [
        {
            "date": idx.strftime("%Y-%m-%d"),
            "portfolio": round(float(port_cum.loc[idx]), 2),
            "benchmark": round(float(bench_cum.loc[idx]), 2),
            "drawdown_pct": round(float(drawdown.loc[idx] * 100.0), 2),
        }
        for idx in port_cum.index
    ]

    # Pairwise correlation matrix (limit to top 10 tickers for clean display)
    corr_tickers = valid_tickers[:10]
    corr_df = returns[corr_tickers].corr().round(2)
    correlation = {
        "tickers": corr_tickers,
        "matrix": corr_df.values.tolist(),
    }

    return {
        "ok": True,
        "benchmark": bench,
        "benchmark_name": BENCHMARKS[bench],
        "period": period,
        "metrics": {
            "ann_return_pct": round(ann_return * 100.0, 2),
            "ann_volatility_pct": round(ann_vol * 100.0, 2),
            "sharpe": round(sharpe, 2),
            "sortino": round(sortino, 2),
            "max_drawdown_pct": round(max_drawdown_pct, 2),
            "var_95_pct": round(var_95_pct, 2),
            "var_95_eur": round(var_95_eur, 2),
            "beta": round(beta, 2),
            "alpha_pct": round(alpha_pct, 2),
        },
        "series": series,
        "correlation": correlation,
    }


@router.get("/exposure")
def get_exposure_breakdown():
    """Returns portfolio weights grouped by Sector, Country/Geography, and Currency."""
    from apiBackend import portfolio_state, get_live_quote

    sectors: dict[str, float] = {}
    countries: dict[str, float] = {}
    currencies: dict[str, float] = {}
    total_val = 0.0

    for ticker, info in portfolio_state.items():
        if info.get("is_macro_only") or float(info.get("shares") or 0) <= 0:
            continue

        val = float(info.get("tr_net_value") or 0.0)
        if val <= 0:
            continue

        try:
            meta = yf.Ticker(ticker).info or {}
        except Exception:
            meta = {}

        sector = meta.get("sector") or ("ETF / Fund" if meta.get("quoteType") == "ETF" else "Other")
        country = meta.get("country") or info.get("region") or "Global"
        currency = (meta.get("currency") or get_live_quote(ticker).get("currency") or "EUR").upper()

        sectors[sector] = sectors.get(sector, 0.0) + val
        countries[country] = countries.get(country, 0.0) + val
        currencies[currency] = currencies.get(currency, 0.0) + val
        total_val += val

    def _format_bucket(bucket: dict[str, float]):
        if total_val <= 0:
            return []
        return sorted(
            [
                {"name": k, "value": round(v, 2), "pct": round((v / total_val) * 100.0, 2)}
                for k, v in bucket.items()
            ],
            key=lambda x: x["value"],
            reverse=True,
        )

    return {
        "ok": True,
        "total_value_eur": round(total_val, 2),
        "sectors": _format_bucket(sectors),
        "countries": _format_bucket(countries),
        "currencies": _format_bucket(currencies),
    }