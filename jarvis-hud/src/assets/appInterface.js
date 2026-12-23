import { useEffect, useState } from "react";
import "./App.css";

const API = "http://localhost:8000/api";

export default function App() {
  const [portfolio, setPortfolio] = useState({});
  const [watchlist, setWatchlist] = useState({});
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [targetList, setTargetList] = useState("Watchlist");
  const [isCountry, setIsCountry] = useState(false);
  const [briefing, setBriefing] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetch(`${API}/assets`)
      .then((r) => r.json())
      .then((data) => {
        setPortfolio(data.portfolio);
        setWatchlist(data.watchlist);
      });
  }, []);

  const handleSearch = async () => {
    if (!query.trim()) return;
    if (isCountry) {
      await addAsset(query);
      return;
    }
    const res = await fetch(`${API}/search?q=${encodeURIComponent(query)}`);
    const data = await res.json();
    setSearchResults(data.quotes || []);
  };

  const addAsset = async (symbolOrCountry) => {
    const res = await fetch(`${API}/assets`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: symbolOrCountry, target: targetList, is_country: isCountry }),
    });
    const data = await res.json();
    setPortfolio(data.portfolio);
    setWatchlist(data.watchlist);
    setSearchResults([]);
    setQuery("");
  };

  const removeAsset = async (listType, key) => {
    const res = await fetch(`${API}/assets/${listType}/${encodeURIComponent(key)}`, { method: "DELETE" });
    const data = await res.json();
    setPortfolio(data.portfolio);
    setWatchlist(data.watchlist);
  };

  const runScan = async () => {
    setLoading(true);
    setBriefing("");
    try {
      const res = await fetch(`${API}/briefing`, { method: "POST" });
      const data = await res.json();
      setBriefing(data.briefing);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="hud-container">
      <header className="jarvis-banner">
        <div className={`arc-reactor ${loading ? "spinning" : ""}`} />
        <div>
          <h1>J.A.R.V.I.S. // FINANCIAL TELEMETRY HUD</h1>
          <p className="subtitle">NEURAL CORE: LLAMA 3.2 • REACT DEV SERVER • REAL-TIME UPLINK</p>
        </div>
      </header>

      <div className="hud-grid">
        {/* Left Command Console */}
        <aside className="hud-panel">
          <h2>TARGET ACQUISITION</h2>
          <div className="toggle-row">
            <button className={!isCountry ? "active" : ""} onClick={() => setIsCountry(false)}>COMPANY / TICKER</button>
            <button className={isCountry ? "active" : ""} onClick={() => setIsCountry(true)}>COUNTRY SECTOR</button>
          </div>

          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={isCountry ? "e.g. Japan, United States..." : "e.g. TSMC, Siemens, Tata Motors..."}
          />

          <select value={targetList} onChange={(e) => setTargetList(e.target.value)}>
            <option value="Watchlist">SAVE TO WATCHLIST (PERMANENT)</option>
            <option value="Portfolio">ADD TO PORTFOLIO (SESSION)</option>
          </select>

          <button className="btn-cyan" onClick={handleSearch}>
            {isCountry ? "⚡ LOCK COUNTRY SECTOR" : "📡 SCAN EXCHANGES"}
          </button>

          {searchResults.length > 0 && (
            <div className="search-dropdown">
              {searchResults.map((q) => (
                <div key={q.symbol} className="search-item" onClick={() => addAsset(q.symbol)}>
                  <strong>{q.symbol}</strong> — {q.shortname || q.longname} ({q.exchDisp})
                </div>
              ))}
            </div>
          )}
        </aside>

        {/* Right Telemetry Panels */}
        <main className="hud-main">
          <div className="lists-row">
            <section className="hud-panel">
              <h2>🔷 ACTIVE PORTFOLIO</h2>
              {Object.entries(portfolio).map(([t, info]) => (
                <div key={t} className="asset-card">
                  <span><strong className="gold">[{t}]</strong> {info.name} — <em>{info.region}</em></span>
                  <button className="btn-del" onClick={() => removeAsset("portfolio", t)}>✕</button>
                </div>
              ))}
            </section>

            <section className="hud-panel">
              <h2>🔶 SAVED WATCHLIST</h2>
              {Object.entries(watchlist).length === 0 && <p className="muted">NO SECONDARY TARGETS LOCKED.</p>}
              {Object.entries(watchlist).map(([t, info]) => (
                <div key={t} className="asset-card watchlist">
                  <span><strong className="gold">[{t}]</strong> {info.name} — <em>{info.region}</em></span>
                  <button className="btn-del" onClick={() => removeAsset("watchlist", t)}>✕</button>
                </div>
              ))}
            </section>
          </div>

          <button className="btn-execute" onClick={runScan} disabled={loading}>
            {loading ? "⏳ SCANNING GLOBAL TELEMETRY & SYNTHESIZING..." : "⚡ INITIATE GLOBAL SCAN & BRIEFING"}
          </button>

          {briefing && (
            <section className="briefing-box">
              <h2>📡 J.A.R.V.I.S. INTELLIGENCE BRIEFING</h2>
              <pre>{briefing}</pre>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
