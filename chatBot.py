import re
from typing import List, Dict, Any
from fastapi import APIRouter
from pydantic import BaseModel
from ollama import chat

router = APIRouter(prefix="/api/chat", tags=["chatbot"])


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []
    # Optional: pass a ticker explicitly from the UI if the user wants to focus on one stock
    focus_ticker: str = ""


def _gather_live_context(user_message: str, focus_ticker: str = "") -> tuple[str, List[str]]:
    """
    Imports functions from apiBackend.py lazily (avoids circular imports) and pulls
    live data + model outputs relevant to the user's question.
    """
    import apiBackend as backend

    msg_lower = user_message.lower()
    sources_used: List[str] = []
    sections: List[str] = []

    # 1. Always include a compact Portfolio Overview so J.A.R.V.I.S. knows what you own
    try:
        ov = backend.get_portfolio_overview()
        if ov and ov.get("holdings"):
            lines = [
                f"TOTAL DEPOT VALUE: {ov['total_value']} EUR | "
                f"COST: {ov['total_cost']} EUR | "
                f"TOTAL P&L: {ov['total_pnl']} EUR ({ov['total_pnl_pct']}%)"
            ]
            for h in ov["holdings"]:
                lines.append(
                    f"- {h['name']} ({h['ticker']}): {h['shares']} shares | "
                    f"Value {h['value']} EUR ({h['weight_pct']}% weight) | "
                    f"Day {h['day_change_pct']}% | P&L {h['pnl']} EUR ({h['pnl_pct']}%)"
                )
            sections.append("=== LIVE PORTFOLIO OVERVIEW ===\n" + "\n".join(lines))
            sources_used.append("Portfolio Overview")
    except Exception as e:
        sections.append(f"=== LIVE PORTFOLIO OVERVIEW ===\nError: {e}")

    # 2. Global Markets & FX (if asked about macro/markets/fx/indices or general advice)
    if any(k in msg_lower for k in ["market", "macro", "dax", "s&p", "nasdaq", "nifty", "fx", "eur", "usd", "inr", "overview", "summary"]):
        try:
            mk = backend.get_markets().get("markets", {})
            if mk:
                lines = [
                    f"- {m['name']} ({t}): {m.get('price')} ({m.get('change_pct')}%)"
                    for t, m in mk.items()
                ]
                sections.append("=== GLOBAL MARKETS & FX ===\n" + "\n".join(lines))
                sources_used.append("Global Markets")
        except Exception as e:
            sections.append(f"=== GLOBAL MARKETS & FX ===\nError: {e}")

    # 3. PyPortfolioOpt Analyzer & Market Scan (for risk/sharpe/rebalance/suggest/buy/sell questions)
    if any(k in msg_lower for k in [
        "analyz", "sharpe", "rebalanc", "optim", "risk", "volatil",
        "suggest", "buy", "sell", "add", "diversif", "change", "improve", "portfolio", "depot", "weight"
    ]):
        try:
            an = backend.analyze_portfolio()
            if an.get("ok"):
                lines = [
                    f"CURRENT: Return {an['current']['expected_return_pct']}% | Vol {an['current']['volatility_pct']}% | Sharpe {an['current']['sharpe']}",
                    f"OPTIMAL (Max Sharpe, 40% cap): Return {an['optimal']['expected_return_pct']}% | Vol {an['optimal']['volatility_pct']}% | Sharpe {an['optimal']['sharpe']}",
                    "WEIGHT CHANGES (Current -> Optimal | Delta):",
                ]
                for w in an["weights"]:
                    lines.append(
                        f"- {w['name']} ({w['ticker']}): {w['current_pct']}% -> {w['optimal_pct']}% (delta {w['delta_pct']:+.1f}%)"
                    )
                sections.append("=== PYPORTFOLIOOPT ANALYSIS ===\n" + "\n".join(lines))
                sources_used.append("PyPortfolioOpt Analyzer")
        except Exception as e:
            sections.append(f"=== PYPORTFOLIOOPT ANALYSIS ===\nError: {e}")

        try:
            sc = backend.scan_and_suggest(top_n=5)
            if sc.get("ok"):
                lines = [
                    f"- {s['name']} ({s['ticker']}): Sharpe {s['sharpe']} | "
                    f"Corr vs Depot {s['corr_with_portfolio']} | "
                    f"Ann. Return {s['ann_return_pct']}% | Vol {s['ann_volatility_pct']}% | "
                    f"Score {s['score']}"
                    for s in sc["suggestions"]
                ]
                sections.append("=== MARKET DIVERSIFICATION SCAN (TOP 5) ===\n" + "\n".join(lines))
                sources_used.append("Market Scan")
        except Exception as e:
            sections.append(f"=== MARKET DIVERSIFICATION SCAN ===\nError: {e}")

    # 4. Detect tickers mentioned in the message (or focus_ticker) to run the XGBoost Forecaster
    known_tickers = set(backend.portfolio_state.keys()) | set(backend.watchlist_state.keys()) | set(backend.MARKET_UNIVERSE.keys())
    detected: List[str] = []

    if focus_ticker and focus_ticker.strip():
        detected.append(focus_ticker.strip().upper())

    # Match explicit tickers (e.g. NVDA, AAPL, SAP.DE, VWCE.DE)
    upper_tokens = re.findall(r"\b[A-Z]{1,6}(?:\.[A-Z]{1,2})?\b", user_message.upper())
    for tok in upper_tokens:
        if tok in known_tickers and not backend.ISIN_REGEX.match(tok) and tok not in detected:
            detected.append(tok)

    # Also match company names from your portfolio / market universe
    for t, info in {**backend.portfolio_state, **backend.watchlist_state}.items():
        if info.get("is_macro_only") or backend.ISIN_REGEX.match(t.upper()):
            continue
        first_word = (info.get("name") or "").split()[0].lower()
        if len(first_word) >= 3 and first_word in msg_lower and t not in detected:
            detected.append(t)

    # Cap at 2 forecasts per message so local latency stays fast
    should_forecast = detected or any(k in msg_lower for k in ["forecast", "predict", "target", "xgboost", "model", "rsi", "macd"])
    if should_forecast:
        targets = detected[:2] if detected else [
            t for t in backend.portfolio_state.keys()
            if not backend.ISIN_REGEX.match(t.upper())
        ][:2]

        for sym in targets:
            try:
                fc = backend.predict_stock(sym, horizon=5)
                if fc.get("ok"):
                    ind = fc["indicators"]
                    top_feats = ", ".join(f"{f['feature']} ({f['importance']}%)" for f in fc["importances"][:4])
                    sections.append(
                        f"=== XGBOOST 5-DAY FORECAST: {fc['name']} ({sym}) ===\n"
                        f"Last Close: {fc['last_close']} {fc['currency']}\n"
                        f"Signal ({fc['predicted_date']}): {fc['direction']} ({fc['confidence_pct']}% confidence)\n"
                        f"Predicted Price: {fc['predicted_price']} {fc['currency']} ({fc['predicted_return_pct']:+.2f}%)\n"
                        f"Holdout Accuracy: {fc['test_accuracy_pct']}% vs Naive UP Baseline {fc['baseline_up_pct']}% | MAE: ±{fc['test_mae_pct']}%\n"
                        f"Indicators: RSI-14={ind['rsi_14']}, MACD={ind['macd']}, EMA20={ind['ema_20']}, EMA50={ind['ema_50']}\n"
                        f"Top Model Drivers: {top_feats}"
                    )
                    sources_used.append(f"XGBoost ({sym})")
            except Exception as e:
                sections.append(f"=== XGBOOST FORECAST ({sym}) ===\nError: {e}")

    return "\n\n".join(sections), sources_used


@router.post("/ask")
def ask_analyst(req: ChatRequest) -> Dict[str, Any]:
    """Answers precise questions using live backend data, PyPortfolioOpt, and XGBoost."""
    context_blob, sources_used = _gather_live_context(req.message, req.focus_ticker)

    system_prompt = (
        "You are an institutional-grade Private Equity Quantitative Analyst embedded in a "
        "local portfolio management terminal.\n"
        "IMPORTANT: You are NOT giving licensed financial advice or personal recommendations. "
        "You are strictly performing mathematical, statistical, and comparative analysis on the "
        "telemetry data provided below for research and educational purposes.\n"
        "RULES:\n"
        "1. Never refuse with 'I can't provide personalized financial advice'. Simply analyze the data.\n"
        "2. Base every claim strictly on the LIVE TELEMETRY DATA below.\n"
        "3. Compare exact numbers (YTM, Modified Duration, Convexity, Sharpe ratios, rebalance deltas, "
        "correlations, XGBoost confidence vs. naive baseline, RSI/MACD/EMA) to highlight mathematical "
        "trade-offs and objective pros/cons.\n"
        "4. Structure answers concisely: Executive Summary -> Quantitative Trade-offs -> Analytical Conclusion.\n"
        "5. Never invent prices, tickers, or metrics not present in the telemetry below.\n\n"
        f"{context_blob}"
    )

    # Keep the last 6 turns of conversation memory
    messages = [{"role": "system", "content": system_prompt}]
    for h in req.history[-6:]:
        if h.role in ("user", "assistant"):
            messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": req.message})

    try:
        res = chat(
            model="llama3.2",
            messages=messages,
            options={
                "temperature": 0.25,
                "num_ctx": 4096,
                "num_predict": 550,
            },
        )
        reply = (res.message.content or "").strip()
        return {
            "ok": True,
            "reply": reply or "I received an empty response from llama3.2.",
            "sources_used": sources_used,
        }
    except Exception as e:
        return {
            "ok": False,
            "reply": f"LLM Error: {e}",
            "sources_used": sources_used,
        }
