from typing import Dict, Any, List
from fastapi import APIRouter

router = APIRouter(prefix="/api/portfolio", tags=["risk-appetite"])

# Keywords to heuristically separate broad diversified ETFs from single equities
ETF_KEYWORDS = ("ETF", "UCITS", "MSCI", "S&P", "INDEX", "WORLD", "ALL-WORLD", "NASDAQ")


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _classify_profile(score: float) -> Dict[str, str]:
    if score < 25:
        return {
            "label": "Conservative",
            "summary": "Capital preservation focus with low equity volatility and minimal drawdown sensitivity.",
        }
    elif score < 45:
        return {
            "label": "Moderate",
            "summary": "Balanced risk posture favoring diversified core funds over high-beta individual stocks.",
        }
    elif score < 65:
        return {
            "label": "Balanced Growth",
            "summary": "Comfortable with standard global equity swings in pursuit of long-term compounding.",
        }
    elif score < 82:
        return {
            "label": "Aggressive Growth",
            "summary": "High tolerance for volatility, concentration, and deeper temporary drawdowns for higher upside.",
        }
    else:
        return {
            "label": "Very Aggressive",
            "summary": "Speculative / high-conviction tilt with elevated Beta, concentration risk, and single-stock exposure.",
        }


def analyze_risk_appetite() -> Dict[str, Any]:
    from apiBackend import get_portfolio_overview
    from analytics import get_risk_and_benchmark

    ov = get_portfolio_overview()
    holdings: List[Dict[str, Any]] = ov.get("holdings", []) if ov else []
    if not holdings:
        return {"ok": False, "error": "No portfolio holdings found."}

    # 1. Concentration (Herfindahl-Hirschman Index: 0 to 10,000) & Top Holding Weight
    weights = [float(h.get("weight_pct") or 0.0) for h in holdings]
    hhi = sum(w ** 2 for w in weights)
    top_weight = max(weights) if weights else 0.0
    # Score 0–100: HHI of 1000 (~10 equal positions) -> low, 5000+ -> very high
    concentration_score = _clamp((hhi - 800) / (4500 - 800) * 100)

    # 2. Single-Stock / Non-ETF Exposure (%)
    single_stock_weight = 0.0
    for h in holdings:
        name_upper = (h.get("name") or "").upper()
        is_etf = any(k in name_upper for k in ETF_KEYWORDS)
        if not is_etf:
            single_stock_weight += float(h.get("weight_pct") or 0.0)
    stock_tilt_score = _clamp(single_stock_weight)

    # 3. Realized 1Y Risk Metrics vs MSCI World (URTH)
    risk = get_risk_and_benchmark(benchmark="URTH", period="1y")
    metrics = risk.get("metrics", {}) if risk.get("ok") else {}

    volatility_pct = float(metrics.get("volatility_pct") or 15.0)
    beta = float(metrics.get("beta") or 1.0)
    max_drawdown_pct = abs(float(metrics.get("max_drawdown_pct") or 15.0))
    var_95_pct = abs(float(metrics.get("var_95_pct") or 1.5))

    # Map each realized metric to a 0–100 risk score
    vol_score = _clamp((volatility_pct - 6.0) / (30.0 - 6.0) * 100)
    beta_score = _clamp((beta - 0.5) / (1.6 - 0.5) * 100)
    dd_score = _clamp((max_drawdown_pct - 5.0) / (35.0 - 5.0) * 100)

    # 4. Weighted Composite Risk Appetite Score (0–100)
    composite_score = round(
        0.25 * vol_score
        + 0.20 * beta_score
        + 0.20 * dd_score
        + 0.20 * stock_tilt_score
        + 0.15 * concentration_score,
        1,
    )

    profile = _classify_profile(composite_score)

    return {
        "ok": True,
        "score": composite_score,
        "profile": profile["label"],
        "summary": profile["summary"],
        "drivers": {
            "volatility_1y_pct": round(volatility_pct, 2),
            "beta_vs_urth": round(beta, 2),
            "max_drawdown_1y_pct": round(max_drawdown_pct, 2),
            "var_95_daily_pct": round(var_95_pct, 2),
            "single_stock_exposure_pct": round(single_stock_weight, 1),
            "top_holding_weight_pct": round(top_weight, 1),
            "hhi_concentration": round(hhi, 0),
        },
        "component_scores": {
            "volatility": round(vol_score, 1),
            "beta": round(beta_score, 1),
            "drawdown": round(dd_score, 1),
            "single_stock_tilt": round(stock_tilt_score, 1),
            "concentration": round(concentration_score, 1),
        },
    }


@router.get("/risk-appetite")
def get_risk_appetite():
    return analyze_risk_appetite()