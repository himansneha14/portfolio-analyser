import { useState, useRef, useEffect } from "react";

const API = "http://localhost:8000/api";

const STARTER_PROMPTS = [
  "Analyze my portfolio and argue what I should rebalance first",
  "Which market scan candidate best diversifies my depot right now?",
  "Run the XGBoost model on NVDA — should I trust the signal?",
  "Give me a sharp risk/reward summary of my holdings and global markets",
];

export default function AnalystChat({ availableTickers = [] }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
       "Private Equity Quantitative Analyst online. Ask about your portfolio allocation, PyPortfolioOpt rebalance deltas, market diversification candidates, bonds, or any equity's XGBoost 5-day forecast — every argument is backed by live backend telemetry.",
      sources: [],
    },
  ]);
  const [input, setInput] = useState("");
  const [focusTicker, setFocusTicker] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  const sendMessage = async (textOverride) => {
    const text = (textOverride ?? input).trim();
    if (!text || busy) return;

    const history = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { role: "user", content: text, sources: [] }]);
    setInput("");
    setBusy(true);

    try {
      const res = await fetch(`${API}/chat/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          history,
          focus_ticker: focusTicker,
        }),
      });
      const data = await res.json();
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply || "No response received.",
          sources: data.sources_used || [],
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Connection error: ${err.message}`,
          sources: [],
        },
      ]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="hud-panel" style={{ display: "flex", flexDirection: "column", height: "72vh", minHeight: "520px" }}>
      <div className="section-header-row" style={{ marginBottom: "12px" }}>
        <div>
      <h2 className="section-heading">EXECUTIVE // QUANT ANALYST</h2>
          <p className="muted" style={{ margin: "2px 0 0", fontSize: "0.78rem" }}>
            Grounded in live Portfolio, PyPortfolioOpt, Market Scan &amp; XGBoost telemetry
          </p>
        </div>

        <select
          value={focusTicker}
          onChange={(e) => setFocusTicker(e.target.value)}
          style={{ width: "auto", minWidth: "180px", marginBottom: 0 }}
          title="Optional ticker to force XGBoost forecast context"
        >
          <option value="">AUTO-DETECT TICKER</option>
          {availableTickers.map((t) => (
            <option key={t} value={t}>
              Focus: {t}
            </option>
          ))}
        </select>
      </div>

      {/* Quick Starter Prompts */}
      <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "12px" }}>
        {STARTER_PROMPTS.map((p) => (
          <button
            key={p}
            className="period-pill"
            disabled={busy}
            onClick={() => sendMessage(p)}
            style={{ fontSize: "0.74rem", textTransform: "none" }}
          >
            {p}
          </button>
        ))}
      </div>

      {/* Message Feed */}
      <div
        style={{
          flex: 1,
          overflowY: "auto",
          padding: "12px",
          border: "1px solid rgba(0,229,255,0.18)",
          borderRadius: "6px",
          background: "rgba(2, 12, 22, 0.55)",
          marginBottom: "12px",
        }}
      >
        {messages.map((m, idx) => {
          const isUser = m.role === "user";
          return (
            <div
              key={idx}
              style={{
                display: "flex",
                justifyContent: isUser ? "flex-end" : "flex-start",
                marginBottom: "12px",
              }}
            >
              <div
                style={{
                  maxWidth: "82%",
                  padding: "10px 14px",
                  borderRadius: "8px",
                  whiteSpace: "pre-wrap",
                  lineHeight: 1.5,
                  fontSize: "0.9rem",
                  background: isUser ? "rgba(0,229,255,0.16)" : "rgba(255,190,11,0.08)",
                  border: isUser
                    ? "1px solid rgba(0,229,255,0.45)"
                    : "1px solid rgba(255,190,11,0.3)",
                }}
              >
                <div
                  style={{
                    fontSize: "0.7rem",
                    letterSpacing: "0.08em",
                    marginBottom: "4px",
                    opacity: 0.75,
                  }}
                >
                  {isUser ? "YOU" : "J.A.R.V.I.S."}
                </div>
                <div>{m.content}</div>
                {m.sources && m.sources.length > 0 && (
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "8px" }}>
                    {m.sources.map((s) => (
                      <span
                        key={s}
                        className="ticker-pill"
                        style={{ fontSize: "0.68rem", padding: "2px 6px" }}
                      >
                        DATA: {s}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {busy && (
          <div className="muted" style={{ fontSize: "0.85rem", fontStyle: "italic" }}>
            Querying live backend models &amp; synthesizing argument with llama3.2...
          </div>
        )}
        <div ref={endRef} />
      </div>

      {/* Input Bar */}
      <div style={{ display: "flex", gap: "10px" }}>
        <input
          style={{ flex: 1, marginBottom: 0 }}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && sendMessage()}
          placeholder="Ask a precise question (e.g. 'Should I trim NVDA or add Gold based on correlation?')..."
        />
        <button
          className="btn-execute scan-btn-compact"
          disabled={busy || !input.trim()}
          onClick={() => sendMessage()}
        >
          {busy ? "THINKING..." : "SEND"}
        </button>
      </div>
    </section>
  );
}
