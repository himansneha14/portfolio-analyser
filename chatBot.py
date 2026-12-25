import json
from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel
from ollama import chat

router = APIRouter(prefix="/api", tags=["chatbot"])


class ChatRequest(BaseModel):
    message: str
    ticker: Optional[str] = None
    history: list[dict] = []


def _build_live_portfolio_context() -> str:
    """Pulls live Trade Republic valuation, risk metrics, and threshold alerts."""
    context_parts = []
    try:
        from apiBackend import get_portfolio_overview, get_threshold_alerts
        ov = get_portfolio_overview()
        if ov and ov.get("holdings"):
            top_holdings = [
                {
                    "ticker": h["ticker"],
                    "name": h["name"],
                    "weight_pct": h["weight_pct"],
                    "value_eur": h["value"],
                    "pnl_pct": h["pnl_pct"],
                    "day_chg_pct": h["day_change_pct"],
                }
                for h in ov["holdings"][:12]
            ]
            context_parts.append(
                f"PORTFOLIO OVERVIEW (EUR): Total Value={ov['total_value']}, Total Cost={ov['total_cost']}, "
                f"Total P&L={ov['total_pnl']} ({ov['total_pnl_pct']}%)\n"
                f"HOLDINGS: {json.dumps(top_holdings)}"
            )

        alerts_res = get_threshold_alerts(move_threshold_pct=4.0)
        if alerts_res.get("alerts"):
            context_parts.append(f"ACTIVE ALERTS: {json.dumps(alerts_res['alerts'])}")
    except Exception as e:
        context_parts.append(f"(Portfolio overview unavailable: {e})")

    try:
        from analytics import get_risk_and_benchmark
        risk = get_risk_and_benchmark(benchmark="URTH", period="1y")
        if risk.get("ok"):
            context_parts.append(
                f"1Y RISK METRICS vs MSCI WORLD (URTH): {json.dumps(risk['metrics'])}"
            )
    except Exception as e:
        context_parts.append(f"(Risk analytics unavailable: {e})")

    return "\n\n".join(context_parts) if context_parts else "No live portfolio context available."


@router.post("/chat")
@router.post("/chat/ask")
def analyst_chat(req: ChatRequest):
    user_msg = req.message.strip()
    if not user_msg:
        return {"ok": False, "error": "Message cannot be empty."}

    live_context = _build_live_portfolio_context()
    ticker_note = f"\nFocus Ticker Selected by User: {req.ticker}" if req.ticker else ""

    system_prompt = (
        "You are an institutional Private Equity Quantitative Analyst embedded inside a live portfolio terminal. "
        "Use the LIVE PORTFOLIO & RISK CONTEXT below to give concise, grounded, numbers-first answers. "
        "Never fabricate holdings, prices, or metrics that aren't in the context. "
        "If asked what-if or allocation questions, reason directly from the actual weights, Sharpe, Sortino, "
        "Max Drawdown, VaR 95%, Alpha, and Beta provided.\n\n"
        f"--- LIVE PORTFOLIO & RISK CONTEXT ---\n{live_context}{ticker_note}\n-------------------------------------"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for h in req.history[-8:]:
        role = h.get("role", "user")
        content = (h.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_msg})

    try:
        res = chat(
            model="dolphin3:8b",
            messages=messages,
            options={"temperature": 0.25, "num_ctx": 4096, "num_predict": 450},
        )
        # Compatible with both ollama object and dict response formats
        if hasattr(res, "message") and res.message is not None:
            reply = (res.message.content or "").strip()
        else:
            reply = (res.get("message", {}).get("content", "")).strip()

        if not reply:
            return {"ok": False, "error": "Model returned an empty response."}

        return {"ok": True, "reply": reply, "response": reply}
    except Exception as e:
        print(f"[CHAT ERROR] {e}")
        return {"ok": False, "error": f"Ollama chat error: {e}"}