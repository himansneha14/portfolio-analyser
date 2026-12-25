import {useEffect, useState} from "react";
import {
    ResponsiveContainer,
    AreaChart,
    Area,
    ComposedChart,
    Line,
    PieChart,
    Pie,
    Cell,
    Legend,
    XAxis,
    YAxis,
    Tooltip,
    CartesianGrid,
} from "recharts";
import AnalystChat from "./analystChat.jsx";
import RiskAnalytics from "./RiskAnalytics.jsx";
import ForecasterBacktest from "./ForecasterBacktest.jsx";
import "./appInterface.css";

const API = "http://localhost:8000/api";
const PIE_COLORS = ["#c9a96e", "#5b7c99", "#34d399", "#8c9bb0", "#a78bfa", "#d97757", "#64748b", "#e5c994"];

const TOOLTIP_STYLE = {
    backgroundColor: "#12151c",
    border: "1px solid rgba(201, 169, 110, 0.45)",
    color: "#f2f4f8",
    borderRadius: "6px",
};

/** Renders LLM bullet points cleanly instead of a raw <pre> block */
function FormattedBriefing({text, emptyText}) {
    if (!text) return <p className="muted briefing-empty">{emptyText}</p>;
    const lines = text
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean);

    return (
        <ul className="briefing-list">
            {lines.map((line, i) => {
                const cleaned = line.replace(/^[-•*]\s*/, "");
                return <li key={i}>{cleaned}</li>;
            })}
        </ul>
    );
}

export default function App() {
    const [portfolio, setPortfolio] = useState({});
    const [watchlist, setWatchlist] = useState({});
    const [markets, setMarkets] = useState({});
    const [query, setQuery] = useState("");
    const [searchResults, setSearchResults] = useState([]);
    const [targetList, setTargetList] = useState("Watchlist");
    const [isCountry, setIsCountry] = useState(false);

    const [countryNews, setCountryNews] = useState({});
    const [companyNews, setCompanyNews] = useState({});
    const [loading, setLoading] = useState(false);
    const [scanError, setScanError] = useState("");
    const [lastUpdated, setLastUpdated] = useState(null);

    // Tab & Chart State
    const [activeTab, setActiveTab] = useState("news"); // "news" | "charts" | "portfolio" | "forecaster" | "chat"
    const [chartTicker, setChartTicker] = useState("SAP.DE");
    const [chartPeriod, setChartPeriod] = useState("1mo");
    const [chartData, setChartData] = useState([]);
    const [chartLoading, setChartLoading] = useState(false);

    // Portfolio Overview, History, Alerts, Risk Appetite & Optimizer State
    const [portfolioOverview, setPortfolioOverview] = useState(null);
    const [portfolioLoading, setPortfolioLoading] = useState(false);
    const [portfolioHistory, setPortfolioHistory] = useState([]);
    const [riskAppetite, setRiskAppetite] = useState(null);
    const [alerts, setAlerts] = useState([]);
    const [analysis, setAnalysis] = useState(null);
    const [scanSuggestions, setScanSuggestions] = useState(null);
    const [optBusy, setOptBusy] = useState(false);

    // ML Stock Forecaster State
    const [fcQuery, setFcQuery] = useState("");
    const [fcResults, setFcResults] = useState([]);
    const [fcLoading, setFcLoading] = useState(false);
    const [fcError, setFcError] = useState("");
    const [fcData, setFcData] = useState(null);

    // Trade Order Modal State
    const [tradeModal, setTradeModal] = useState(null);
    const [tradeStatus, setTradeStatus] = useState("");
    const [tradeBusy, setTradeBusy] = useState(false);

    useEffect(() => {
        fetch(`${API}/assets`)
            .then((r) => r.json())
            .then((data) => {
                setPortfolio(data.portfolio || {});
                setWatchlist(data.watchlist || {});
            });

        fetch(`${API}/markets`)
            .then((r) => r.json())
            .then((data) => setMarkets(data.markets || {}));

        fetch(`${API}/alerts`)
            .then((r) => r.json())
            .then((data) => setAlerts(data.alerts || []))
            .catch(() => {});
    }, []);

    useEffect(() => {
        if (activeTab !== "charts" || !chartTicker) return;
        setChartLoading(true);
        fetch(`${API}/chart/${encodeURIComponent(chartTicker)}?period=${chartPeriod}`)
            .then((r) => r.json())
            .then((data) => setChartData(data.points || []))
            .catch(() => setChartData([]))
            .finally(() => setChartLoading(false));
    }, [activeTab, chartTicker, chartPeriod]);

    useEffect(() => {
        if (activeTab !== "portfolio") return;

        const loadPortfolio = (showLoader = false) => {
            if (showLoader) setPortfolioLoading(true);
            fetch(`${API}/portfolio/overview`)
                .then((r) => r.json())
                .then((data) => setPortfolioOverview(data))
                .catch(() => {
                })
                .finally(() => {
                    if (showLoader) setPortfolioLoading(false);
                });
        };

        loadPortfolio(true); // immediate fetch when opening the tab
        fetch(`${API}/portfolio/history`)
            .then((r) => r.json())
            .then((data) => setPortfolioHistory(data.snapshots || []))
            .catch(() => {});

        fetch(`${API}/portfolio/risk-appetite`)
            .then((r) => r.json())
            .then((data) => {
                if (data.ok) setRiskAppetite(data);
            })
            .catch(() => {});

        const timer = setInterval(() => loadPortfolio(false), 30000); // auto-refresh every 30s
        return () => clearInterval(timer);
    }, [activeTab]);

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
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({query: symbolOrCountry, target: targetList, is_country: isCountry}),
        });
        const data = await res.json();
        setPortfolio(data.portfolio || {});
        setWatchlist(data.watchlist || {});
        setSearchResults([]);
        setQuery("");
    };

    const removeAsset = async (listType, key) => {
        const res = await fetch(`${API}/assets/${listType}/${encodeURIComponent(key)}`, {method: "DELETE"});
        const data = await res.json();
        setPortfolio(data.portfolio || {});
        setWatchlist(data.watchlist || {});
    };

    const runScan = async () => {
        setLoading(true);
        setScanError("");
        try {
            const res = await fetch(`${API}/briefing`, {method: "POST"});
            if (!res.ok) throw new Error(`Backend HTTP ${res.status}`);
            const data = await res.json();
            setMarkets(data.markets || markets);
            setCountryNews(data.country_news || {});
            setCompanyNews(data.company_news || {});
            setLastUpdated(new Date().toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}));
        } catch (err) {
            setScanError(`Scan failed: ${err.message}`);
        } finally {
            setLoading(false);
        }
    };

    const runPortfolioOptimizer = async () => {
        setOptBusy(true);
        try {
            const [aRes, sRes] = await Promise.all([
                fetch(`${API}/portfolio/analyze`).then((r) => r.json()),
                fetch(`${API}/portfolio/scan-suggest`).then((r) => r.json()),
            ]);
            setAnalysis(aRes);
            setScanSuggestions(sRes);
        } finally {
            setOptBusy(false);
        }
    };

    const handleFcSearch = async () => {
        if (!fcQuery.trim()) return;
        setFcError("");
        const res = await fetch(`${API}/search?q=${encodeURIComponent(fcQuery)}`);
        const data = await res.json();
        setFcResults(data.quotes || []);
    };

    const runForecast = async (symbol) => {
        setFcResults([]);
        setFcQuery(symbol);
        setFcLoading(true);
        setFcError("");
        setFcData(null);
        try {
            const res = await fetch(`${API}/predict/${encodeURIComponent(symbol)}`);
            const data = await res.json();
            if (!data.ok) {
                setFcError(data.error || "Forecast failed.");
            } else {
                setFcData(data);
            }
        } catch (err) {
            setFcError(`Request failed: ${err.message}`);
        } finally {
            setFcLoading(false);
        }
    };

    const submitTradeOrder = async () => {
        if (!tradeModal) return;
        setTradeBusy(true);
        setTradeStatus("");
        try {
            const res = await fetch(`${API}/trade/order`, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    isin: tradeModal.isin,
                    side: tradeModal.side,
                    size: Number(tradeModal.size),
                    order_type: tradeModal.orderType,
                    limit_price: tradeModal.orderType === "limit" ? Number(tradeModal.limitPrice) : null,
                    dry_run: tradeModal.dryRun,
                }),
            });
            const data = await res.json();
            if (!data.ok) {
                setTradeStatus(`Error: ${data.error}`);
            } else {
                setTradeStatus(data.message || `Order sent: ${JSON.stringify(data.result)}`);
            }
        } catch (err) {
            setTradeStatus(`Request failed: ${err.message}`);
        } finally {
            setTradeBusy(false);
        }
    };

    const renderPriceBadge = (info) => {
        if (info.is_macro_only || info.price == null) return null;
        const isUp = info.change_pct >= 0;
        return (
            <span className={`price-badge ${isUp ? "up" : "down"}`}>
                {info.price} {info.currency}{" "}
                {info.change_pct != null && `(${isUp ? "+" : ""}${info.change_pct}%)`}
            </span>
        );
    };

    const portfolioCompanies = Object.entries(portfolio).filter(([, info]) => !info.is_macro_only);
    const watchlistCompanies = Object.entries(watchlist).filter(([, info]) => !info.is_macro_only);

    const savedCountries = {};
    Object.entries(portfolio).forEach(([key, info]) => {
        if (info.is_macro_only) savedCountries[info.region] = {listType: "portfolio", key};
    });
    Object.entries(watchlist).forEach(([key, info]) => {
        if (info.is_macro_only) savedCountries[info.region] = {listType: "watchlist", key};
    });

    const allCountryRegions = Array.from(
        new Set([...Object.keys(savedCountries), ...Object.keys(countryNews)])
    );

    return (
        <div className="hud-container">
            {/* Top Executive Header + Underline Navigation */}
            <header className="jarvis-topbar">
                <div className="jarvis-brand">
                    <div className={`arc-reactor ${loading ? "spinning" : ""}`}/>
                    <div>
                        <h1>PRIVATE EQUITY // PORTFOLIO TERMINAL</h1>
                        <p className="subtitle">INSTITUTIONAL ANALYTICS • LOCAL INTELLIGENCE • LIVE MARKET FEED</p>
                    </div>
                </div>

                <nav className="hud-nav" role="tablist" aria-label="Dashboard views">
                    <button
                        role="tab"
                        aria-selected={activeTab === "news"}
                        className={`hud-nav-tab ${activeTab === "news" ? "active" : ""}`}
                        onClick={() => setActiveTab("news")}
                    >
                        NEWS &amp; BRIEFING
                    </button>
                    <button
                        role="tab"
                        aria-selected={activeTab === "charts"}
                        className={`hud-nav-tab ${activeTab === "charts" ? "active" : ""}`}
                        onClick={() => setActiveTab("charts")}
                    >
                        STOCK CHARTS
                    </button>
                    <button
                        role="tab"
                        aria-selected={activeTab === "portfolio"}
                        className={`hud-nav-tab ${activeTab === "portfolio" ? "active" : ""}`}
                        onClick={() => setActiveTab("portfolio")}
                    >
                        PORTFOLIO
                        {alerts.length > 0 && (
                            <span style={{
                                marginLeft: "6px",
                                padding: "1px 6px",
                                fontSize: "0.7rem",
                                borderRadius: "10px",
                                background: "rgba(201, 169, 110, 0.2)",
                                color: "#c9a96e",
                                border: "1px solid rgba(201, 169, 110, 0.5)",
                            }}>
                                {alerts.length}
                            </span>
                        )}
                    </button>
                    <button
                        role="tab"
                        aria-selected={activeTab === "forecaster"}
                        className={`hud-nav-tab ${activeTab === "forecaster" ? "active" : ""}`}
                        onClick={() => setActiveTab("forecaster")}
                    >
                        FORECASTER
                    </button>
                    <button
                        role="tab"
                        aria-selected={activeTab === "chat"}
                        className={`hud-nav-tab ${activeTab === "chat" ? "active" : ""}`}
                        onClick={() => setActiveTab("chat")}
                    >
                        ANALYST
                    </button>
                </nav>
            </header>

            {/* Global Exchanges & FX Ticker Strip */}
            {Object.keys(markets).length > 0 && (
                <section className="markets-bar">
                    {Object.entries(markets).map(([ticker, m]) => {
                        const isUp = m.change_pct >= 0;
                        return (
                            <div key={ticker} className="market-chip">
                                <span className="market-name">{m.name}</span>
                                <span className="market-val">{m.price ?? "N/A"}</span>
                                {m.change_pct != null && (
                                    <span className={`market-chg ${isUp ? "up" : "down"}`}>
                                        {isUp ? "+" : ""}{m.change_pct}%
                                    </span>
                                )}
                            </div>
                        );
                    })}
                </section>
            )}

            {/* TAB 1: NEWS & BRIEFING */}
            {activeTab === "news" && (
                <div className="news-layout">
                    {/* Left Sticky Command Rail */}
                    <aside className="hud-panel command-rail">
                        <h2 className="panel-label">TARGET ACQUISITION</h2>
                        <div className="toggle-row">
                            <button className={!isCountry ? "active" : ""} onClick={() => setIsCountry(false)}>
                                COMPANY
                            </button>
                            <button className={isCountry ? "active" : ""} onClick={() => setIsCountry(true)}>
                                COUNTRY
                            </button>
                        </div>

                        <input
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
                            placeholder={isCountry ? "e.g. Japan, USA..." : "e.g. TSMC, Siemens..."}
                        />

                        <select value={targetList} onChange={(e) => setTargetList(e.target.value)}>
                            <option value="Watchlist">SAVE TO WATCHLIST</option>
                            <option value="Portfolio">ADD TO PORTFOLIO</option>
                        </select>

                        <button className="btn-cyan" onClick={handleSearch}>
                            {isCountry ? "ADD COUNTRY SECTOR" : "SEARCH EXCHANGES"}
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

                        <div className="rail-divider"/>

                        <h2 className="panel-label">ACTIVE PORTFOLIO ({portfolioCompanies.length})</h2>
                        <div className="rail-list">
                            {portfolioCompanies.length === 0 && <p className="muted">No active positions.</p>}
                            {portfolioCompanies.map(([t, info]) => (
                                <div key={t} className="rail-asset-item">
                                    <div className="rail-asset-meta">
                                        <span className="gold">{t}</span>
                                        <span className="rail-asset-name">{info.name}</span>
                                    </div>
                                    <div className="rail-asset-right">
                                        {renderPriceBadge(info)}
                                        <button className="btn-del" onClick={() => removeAsset("portfolio", t)}>✕</button>
                                    </div>
                                </div>
                            ))}
                        </div>

                        <div className="rail-divider"/>

                        <h2 className="panel-label">WATCHLIST ({watchlistCompanies.length})</h2>
                        <div className="rail-list">
                            {watchlistCompanies.length === 0 && <p className="muted">No watched companies.</p>}
                            {watchlistCompanies.map(([t, info]) => (
                                <div key={t} className="rail-asset-item">
                                    <div className="rail-asset-meta">
                                        <span className="gold">{t}</span>
                                        <span className="rail-asset-name">{info.name}</span>
                                    </div>
                                    <div className="rail-asset-right">
                                        {renderPriceBadge(info)}
                                        <button className="btn-del" onClick={() => removeAsset("watchlist", t)}>✕</button>
                                    </div>
                                </div>
                            ))}
                        </div>
                    </aside>

                    {/* Right Intelligence Feed */}
                    <main className="briefing-feed">
                        <div className="hud-panel briefing-action-bar">
                            <div>
                                <h2 className="panel-label" style={{marginBottom: "2px"}}>GLOBAL INTELLIGENCE BRIEFING</h2>
                                <p className="muted" style={{margin: 0, fontSize: "0.78rem"}}>
                                    {lastUpdated
                                        ? `Last synchronized at ${lastUpdated}`
                                        : "Ready to synthesize macro & corporate briefings."}
                                </p>
                            </div>
                            <button className="btn-execute scan-btn-compact" onClick={runScan} disabled={loading}>
                                {loading ? "SYNTHESIZING..." : "INITIATE BRIEFING"}
                            </button>
                        </div>

                        {scanError && <div className="hud-panel down" style={{padding: "12px 16px"}}>{scanError}</div>}

                        {allCountryRegions.length > 0 && (
                            <section>
                                <div className="section-header-row">
                                    <h2 className="section-heading">MACRO &amp; COUNTRY ECONOMICS</h2>
                                    <span className="section-count">{allCountryRegions.length} REGIONS</span>
                                </div>
                                <div className="macro-grid">
                                    {allCountryRegions.map((region) => {
                                        const entry = countryNews[region];
                                        const savedMeta = savedCountries[region];
                                        return (
                                            <article key={region} className="hud-panel news-card macro-card">
                                                <div className="news-card-header">
                                                    <h3 className="gold">{region.toUpperCase()}</h3>
                                                    {savedMeta && (
                                                        <button
                                                            className="btn-del"
                                                            title={`Remove ${region}`}
                                                            onClick={() => removeAsset(savedMeta.listType, savedMeta.key)}
                                                        >
                                                            ✕
                                                        </button>
                                                    )}
                                                </div>
                                                <FormattedBriefing
                                                    text={entry?.summary}
                                                    emptyText={`Run a briefing to load macro economics coverage for ${region}.`}
                                                />
                                            </article>
                                        );
                                    })}
                                </div>
                            </section>
                        )}

                        <section>
                            <div className="section-header-row">
                                <h2 className="section-heading">CORPORATE &amp; EARNINGS FEED</h2>
                                <span className="section-count">{Object.keys(companyNews).length} REPORTS</span>
                            </div>
                            {Object.keys(companyNews).length === 0 ? (
                                <div className="hud-panel empty-feed-card">
                                    <p className="muted">
                                        Click <strong>INITIATE BRIEFING</strong> above to pull the latest non-geopolitical
                                        corporate news and AI summaries for your holdings and watchlist.
                                    </p>
                                </div>
                            ) : (
                                <div className="company-grid">
                                    {Object.entries(companyNews).map(([ticker, c]) => (
                                        <article key={ticker} className="hud-panel news-card company-card">
                                            <div className="news-card-header">
                                                <div>
                                                    <div className="ticker-line">
                                                        <span className="ticker-pill">{ticker}</span>
                                                        <span className="muted region-tag">{c.region}</span>
                                                    </div>
                                                    <h3 className="gold card-company-name">{c.name}</h3>
                                                </div>
                                                {renderPriceBadge(c)}
                                            </div>
                                            <FormattedBriefing
                                                text={c.summary}
                                                emptyText="No recent corporate news found."
                                            />
                                        </article>
                                    ))}
                                </div>
                            )}
                        </section>
                    </main>
                </div>
            )}

            {/* TAB 2: STOCK CHARTS */}
            {activeTab === "charts" && (
                <section className="hud-panel">
                    <div className="section-header-row" style={{marginBottom: "16px"}}>
                        <h2 className="section-heading">EQUITY PERFORMANCE — {chartTicker}</h2>
                    </div>

                    <div style={{
                        display: "flex",
                        gap: "12px",
                        flexWrap: "wrap",
                        marginBottom: "18px",
                        alignItems: "center"
                    }}>
                        <select
                            style={{width: "auto", minWidth: "260px", marginBottom: 0}}
                            value={chartTicker}
                            onChange={(e) => setChartTicker(e.target.value)}
                        >
                            {[...portfolioCompanies, ...watchlistCompanies].map(([t, info]) => (
                                <option key={t} value={t}>
                                    {t} — {info.name}
                                </option>
                            ))}
                            {Object.entries(markets).map(([t, m]) => (
                                <option key={t} value={t}>
                                    {t} — {m.name}
                                </option>
                            ))}
                        </select>

                        <div className="period-pills">
                            {["1d", "5d", "1mo", "3mo", "6mo", "1y", "5y", "max"].map((p) => (
                                <button
                                    key={p}
                                    className={`period-pill ${chartPeriod === p ? "active" : ""}`}
                                    onClick={() => setChartPeriod(p)}
                                >
                                    {p.toUpperCase()}
                                </button>
                            ))}
                        </div>
                    </div>

                    {chartLoading ? (
                        <p className="muted">Loading {chartTicker} chart...</p>
                    ) : chartData.length === 0 ? (
                        <p className="muted">No chart data available for {chartTicker}.</p>
                    ) : (
                        <div style={{width: "100%", height: "420px"}}>
                            <ResponsiveContainer width="100%" height="100%">
                                <AreaChart data={chartData}>
                                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                                    <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                                    <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}}/>
                                    <Tooltip contentStyle={TOOLTIP_STYLE}/>
                                    <Area
                                        type="monotone"
                                        dataKey="close"
                                        stroke="#c9a96e"
                                        strokeWidth={2}
                                        fill="rgba(201, 169, 110, 0.14)"
                                    />
                                </AreaChart>
                            </ResponsiveContainer>
                        </div>
                    )}
                </section>
            )}

            {/* TAB 3: PORTFOLIO */}
            {activeTab === "portfolio" && (
                <section className="hud-panel">
                    <div className="section-header-row" style={{marginBottom: "18px"}}>
                        <h2 className="section-heading">PORTFOLIO ALLOCATION &amp; PERFORMANCE</h2>
                    </div>

                    {alerts.length > 0 && (
                        <div
                            style={{
                                marginBottom: "18px",
                                padding: "12px 16px",
                                borderRadius: "6px",
                                background: "rgba(201, 169, 110, 0.08)",
                                border: "1px solid rgba(201, 169, 110, 0.35)",
                            }}
                        >
                            <div className="market-name" style={{marginBottom: "6px", color: "#c9a96e"}}>
                                ACTIVE ALERTS ({alerts.length})
                            </div>
                            <div style={{display: "flex", flexWrap: "wrap", gap: "10px", fontSize: "0.82rem"}}>
                                {alerts.map((a, i) => (
                                    <span key={`${a.ticker}-${i}`} className={a.severity === "high" ? "down" : ""}>
                                        <strong>{a.ticker}</strong>: {a.message}
                                    </span>
                                ))}
                            </div>
                        </div>
                    )}

                    {portfolioLoading ? (
                        <p className="muted">Loading Trade Republic portfolio data...</p>
                    ) : !portfolioOverview || portfolioOverview.holdings.length === 0 ? (
                        <p className="muted">No portfolio holdings found. Make sure tr_portfolio.json is exported.</p>
                    ) : (
                        <>
                            <div className="kpi-row">
                                <div className="kpi-card">
                                    <div className="market-name">TOTAL VALUE</div>
                                    <div className="market-val" style={{fontSize: "1.45rem"}}>
                                        {portfolioOverview.total_value.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR
                                    </div>
                                </div>
                                {portfolioOverview.total_pnl != null && (
                                    <div className="kpi-card">
                                        <div className="market-name">TOTAL P&amp;L</div>
                                        <div
                                            className={`market-val ${portfolioOverview.total_pnl >= 0 ? "up" : "down"}`}
                                            style={{fontSize: "1.45rem"}}
                                        >
                                            {portfolioOverview.total_pnl >= 0 ? "+" : ""}
                                            {portfolioOverview.total_pnl.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR
                                            {" "}({portfolioOverview.total_pnl_pct >= 0 ? "+" : ""}
                                            {portfolioOverview.total_pnl_pct}%)
                                        </div>
                                    </div>
                                )}
                                <div className="kpi-card">
                                    <div className="market-name">POSITIONS</div>
                                    <div className="market-val" style={{fontSize: "1.45rem"}}>
                                        {portfolioOverview.holdings.length}
                                    </div>
                                </div>
                            </div>

                            {riskAppetite && (
                                <div
                                    className="kpi-card"
                                    style={{
                                        marginBottom: "24px",
                                        borderLeft: "3px solid #c9a96e",
                                    }}
                                >
                                    <div style={{display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px"}}>
                                        <span className="market-name">RISK APPETITE PROFILE</span>
                                        <span className="gold" style={{fontWeight: 700, fontSize: "1.1rem"}}>
                                            {riskAppetite.profile} ({riskAppetite.score} / 100)
                                        </span>
                                    </div>
                                    <p className="muted" style={{margin: "0 0 10px 0", fontSize: "0.82rem"}}>
                                        {riskAppetite.summary}
                                    </p>
                                    <div style={{display: "flex", flexWrap: "wrap", gap: "14px", fontSize: "0.78rem"}}>
                                        <span>1Y Vol: <strong>{riskAppetite.drivers.volatility_1y_pct}%</strong></span>
                                        <span>Beta: <strong>{riskAppetite.drivers.beta_vs_urth}</strong></span>
                                        <span>Max DD: <strong className="down">-{riskAppetite.drivers.max_drawdown_1y_pct}%</strong></span>
                                        <span>Single-Stock Tilt: <strong>{riskAppetite.drivers.single_stock_exposure_pct}%</strong></span>
                                        <span>Top Holding: <strong>{riskAppetite.drivers.top_holding_weight_pct}%</strong></span>
                                    </div>
                                </div>
                            )}

                            {portfolioHistory.length > 0 && (
                                <div style={{width: "100%", height: "220px", marginBottom: "28px"}}>
                                    <h3 className="panel-label" style={{marginBottom: "8px"}}>
                                        DAILY NET-WORTH SNAPSHOTS (EUR)
                                    </h3>
                                    <ResponsiveContainer width="100%" height="100%">
                                        <AreaChart data={portfolioHistory}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                                            <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                                            <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}}/>
                                            <Tooltip
                                                formatter={(val) => [`${Number(val).toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR`, "Net Worth"]}
                                                contentStyle={TOOLTIP_STYLE}
                                            />
                                            <Area
                                                type="monotone"
                                                dataKey="total_value_eur"
                                                stroke="#c9a96e"
                                                strokeWidth={2}
                                                fill="rgba(201, 169, 110, 0.14)"
                                            />
                                        </AreaChart>
                                    </ResponsiveContainer>
                                </div>
                            )}

                            <div style={{width: "100%", height: "380px", marginBottom: "28px"}}>
                                <ResponsiveContainer width="100%" height="100%">
                                    <PieChart>
                                        <Pie
                                            data={portfolioOverview.holdings.filter((h) => h.value > 0)}
                                            dataKey="value"
                                            nameKey="name"
                                            cx="50%"
                                            cy="50%"
                                            innerRadius="48%"
                                            outerRadius="80%"
                                            paddingAngle={2}
                                        >
                                            {portfolioOverview.holdings
                                                .filter((h) => h.value > 0)
                                                .map((entry, idx) => (
                                                    <Cell key={entry.ticker}
                                                          fill={PIE_COLORS[idx % PIE_COLORS.length]}/>
                                                ))}
                                        </Pie>
                                        <Tooltip
                                            formatter={(val, name, item) => [
                                                `${Number(val).toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR (${item.payload.weight_pct}%)`,
                                                name,
                                            ]}
                                            contentStyle={TOOLTIP_STYLE}
                                        />
                                        <Legend/>
                                    </PieChart>
                                </ResponsiveContainer>
                            </div>

                            <div style={{overflowX: "auto"}}>
                                <table className="hud-table">
                                    <thead>
                                    <tr>
                                        <th>ASSET</th>
                                        <th>SHARES</th>
                                        <th>PRICE</th>
                                        <th>VALUE</th>
                                        <th>WEIGHT</th>
                                        <th>DAY CHG</th>
                                        <th>TOTAL P&amp;L</th>
                                        <th>ACTION</th>
                                    </tr>
                                    </thead>
                                    <tbody>
                                    {portfolioOverview.holdings.map((h, idx) => (
                                        <tr key={h.ticker}>
                                            <td>
                                                <span
                                                    className="color-dot"
                                                    style={{backgroundColor: PIE_COLORS[idx % PIE_COLORS.length]}}
                                                />
                                                <strong className="gold">{h.name}</strong>{" "}
                                                <span className="muted">({h.ticker})</span>
                                            </td>
                                            <td>{h.shares}</td>
                                            <td>{h.price != null ? `${h.price} ${h.currency}` : "—"}</td>
                                            <td style={{fontWeight: 700}}>
                                                {h.value.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR
                                            </td>
                                            <td>{h.weight_pct}%</td>
                                            <td className={h.day_change_pct >= 0 ? "up" : "down"}>
                                                {h.day_change_pct != null ? `${h.day_change_pct >= 0 ? "+" : ""}${h.day_change_pct}%` : "—"}
                                            </td>
                                            <td className={h.pnl >= 0 ? "up" : "down"} style={{fontWeight: 600}}>
                                                {h.pnl != null
                                                    ? `${h.pnl >= 0 ? "+" : ""}${h.pnl.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR (${h.pnl_pct >= 0 ? "+" : ""}${h.pnl_pct}%)`
                                                    : "—"}
                                            </td>
                                            <td>
                                                <button
                                                    className="period-pill"
                                                    onClick={() => {
                                                        setTradeStatus("");
                                                        setTradeModal({
                                                            isin: h.isin,
                                                            name: h.name,
                                                            price: h.price,
                                                            side: "buy",
                                                            size: 1,
                                                            orderType: "limit",
                                                            limitPrice: h.price || "",
                                                            dryRun: true,
                                                        });
                                                    }}
                                                >
                                                    TRADE
                                                </button>
                                            </td>
                                        </tr>
                                    ))}
                                    </tbody>
                                </table>
                            </div>

                            {/* OPTIMIZER & MARKET DIVERSIFICATION SCAN */}
                            <div style={{
                                marginTop: "24px",
                                borderTop: "1px solid rgba(255,255,255,0.08)",
                                paddingTop: "18px"
                            }}>
                                <div className="section-header-row" style={{marginBottom: "14px"}}>
                                    <h3 className="section-heading">OPTIMIZER &amp; MARKET DIVERSIFICATION SCAN</h3>
                                    <button className="btn-execute scan-btn-compact" disabled={optBusy}
                                            onClick={runPortfolioOptimizer}>
                                        {optBusy ? "ANALYZING..." : "ANALYZE & SCAN MARKET"}
                                    </button>
                                </div>

                                {analysis && !analysis.ok && <p className="down">{analysis.error}</p>}

                                {analysis?.ok && (
                                    <>
                                        <div className="kpi-row">
                                            <div className="kpi-card">
                                                <div className="market-name">CURRENT SHARPE</div>
                                                <div className="market-val">{analysis.current.sharpe}</div>
                                                <div className="muted" style={{fontSize: "0.78rem"}}>
                                                    Ret {analysis.current.expected_return_pct}% •
                                                    Vol {analysis.current.volatility_pct}%
                                                </div>
                                            </div>
                                            <div className="kpi-card">
                                                <div className="market-name">OPTIMAL SHARPE (MAX)</div>
                                                <div className="market-val up">{analysis.optimal.sharpe}</div>
                                                <div className="muted" style={{fontSize: "0.78rem"}}>
                                                    Ret {analysis.optimal.expected_return_pct}% •
                                                    Vol {analysis.optimal.volatility_pct}%
                                                </div>
                                            </div>
                                        </div>

                                        <div style={{overflowX: "auto"}}>
                                            <table className="hud-table" style={{marginTop: "12px"}}>
                                                <thead>
                                                <tr>
                                                    <th>HOLDING</th>
                                                    <th>CURRENT %</th>
                                                    <th>OPTIMAL %</th>
                                                    <th>REBALANCE DELTA</th>
                                                </tr>
                                                </thead>
                                                <tbody>
                                                {analysis.weights.map((w) => (
                                                    <tr key={w.ticker}>
                                                        <td>
                                                            <strong className="gold">{w.name}</strong> <span
                                                            className="muted">({w.ticker})</span>
                                                        </td>
                                                        <td>{w.current_pct}%</td>
                                                        <td>{w.optimal_pct}%</td>
                                                        <td className={w.delta_pct >= 0 ? "up" : "down"}>
                                                            {w.delta_pct >= 0 ? "+" : ""}{w.delta_pct}%
                                                        </td>
                                                    </tr>
                                                ))}
                                                </tbody>
                                            </table>
                                        </div>
                                    </>
                                )}

                                {scanSuggestions && !scanSuggestions.ok &&
                                    <p className="down">{scanSuggestions.error}</p>}

                                {scanSuggestions?.ok && (
                                    <div style={{overflowX: "auto"}}>
                                        <table className="hud-table" style={{marginTop: "18px"}}>
                                            <thead>
                                            <tr>
                                                <th>SUGGESTED ADD</th>
                                                <th>SHARPE</th>
                                                <th>CORR VS PORTFOLIO</th>
                                                <th>ANN. RETURN</th>
                                                <th>VOLATILITY</th>
                                            </tr>
                                            </thead>
                                            <tbody>
                                            {scanSuggestions.suggestions.map((s) => (
                                                <tr key={s.ticker}>
                                                    <td>
                                                        <strong className="gold">{s.name}</strong> <span
                                                        className="muted">({s.ticker})</span>
                                                    </td>
                                                    <td className="up">{s.sharpe}</td>
                                                    <td>{s.corr_with_portfolio}</td>
                                                    <td>{s.ann_return_pct}%</td>
                                                    <td>{s.ann_volatility_pct}%</td>
                                                </tr>
                                            ))}
                                            </tbody>
                                        </table>
                                    </div>
                                )}
                            </div>

                            {/* RISK ANALYTICS, BENCHMARK (BASE 100) & EXPOSURE DONUTS */}
                            <RiskAnalytics/>
                        </>
                    )}
                </section>
            )}

            {/* TAB 4: XGBoost + pandas-ta-classic Stock Forecaster */}
            {activeTab === "forecaster" && (
                <section className="hud-panel">
                    <div className="section-header-row" style={{marginBottom: "16px"}}>
                        <h2 className="section-heading">QUANTITATIVE FORECASTING ENGINE</h2>
                    </div>

                    <div style={{
                        display: "flex",
                        gap: "10px",
                        flexWrap: "wrap",
                        marginBottom: "16px",
                        position: "relative"
                    }}>
                        <input
                            style={{flex: 1, minWidth: "240px", marginBottom: 0}}
                            value={fcQuery}
                            onChange={(e) => setFcQuery(e.target.value)}
                            onKeyDown={(e) => e.key === "Enter" && handleFcSearch()}
                            placeholder="Search stock name or ticker (e.g. NVDA, SAP, Apple)..."
                        />
                        <button
                            className="btn-cyan"
                            style={{width: "auto", margin: 0, padding: "0 20px"}}
                            onClick={handleFcSearch}
                        >
                            SEARCH
                        </button>
                        <button
                            className="btn-execute scan-btn-compact"
                            disabled={fcLoading || !fcQuery.trim()}
                            onClick={() => runForecast(fcQuery.trim().toUpperCase())}
                        >
                            {fcLoading ? "TRAINING..." : "FORECAST TICKER"}
                        </button>
                    </div>

                    {fcResults.length > 0 && (
                        <div className="search-dropdown" style={{marginBottom: "16px"}}>
                            {fcResults.map((q) => (
                                <div key={q.symbol} className="search-item" onClick={() => runForecast(q.symbol)}>
                                    <strong>{q.symbol}</strong> — {q.shortname || q.longname} ({q.exchDisp})
                                </div>
                            ))}
                        </div>
                    )}

                    {fcError && <p className="down">{fcError}</p>}
                    {fcLoading && (
                        <p className="muted">
                            Fetching 5y OHLCV, computing RSI/MACD/EMAs, and training regularized XGBoost...
                        </p>
                    )}

                    {fcData && (
                        <>
                            <div className="kpi-row">
                                <div className="kpi-card">
                                    <div className="market-name">{fcData.horizon_days}-DAY SIGNAL
                                        ({fcData.predicted_date})
                                    </div>
                                    <div
                                        className={`market-val ${fcData.direction === "UP" ? "up" : "down"}`}
                                        style={{fontSize: "1.45rem"}}
                                    >
                                        {fcData.direction === "UP" ? "▲ UP" : "▼ DOWN"} ({fcData.confidence_pct}%)
                                    </div>
                                </div>

                                <div className="kpi-card">
                                    <div className="market-name">PREDICTED TARGET</div>
                                    <div className="market-val" style={{fontSize: "1.45rem"}}>
                                        {fcData.predicted_price} {fcData.currency}
                                    </div>
                                    <div
                                        className={fcData.predicted_return_pct >= 0 ? "up" : "down"}
                                        style={{fontSize: "0.82rem"}}
                                    >
                                        {fcData.predicted_return_pct >= 0 ? "+" : ""}
                                        {fcData.predicted_return_pct}% vs {fcData.last_close}
                                    </div>
                                </div>

                                <div className="kpi-card">
                                    <div className="market-name">BACKTEST ACCURACY (20% HOLDOUT)</div>
                                    <div className="market-val" style={{fontSize: "1.45rem"}}>
                                        {fcData.test_accuracy_pct}%
                                    </div>
                                    <div className="muted" style={{fontSize: "0.78rem"}}>
                                        MAE: ±{fcData.test_mae_pct}% • Naive UP: {fcData.baseline_up_pct}%
                                    </div>
                                </div>

                                <div className="kpi-card">
                                    <div className="market-name">INDICATORS (RSI / MACD)</div>
                                    <div className="market-val" style={{fontSize: "1.1rem"}}>
                                        RSI {fcData.indicators.rsi_14 ?? "—"} • MACD {fcData.indicators.macd ?? "—"}
                                    </div>
                                    <div className="muted" style={{fontSize: "0.78rem"}}>
                                        EMA20: {fcData.indicators.ema_20 ?? "—"} |
                                        EMA50: {fcData.indicators.ema_50 ?? "—"}
                                    </div>
                                </div>
                            </div>

                            <div style={{width: "100%", height: "380px", marginBottom: "24px"}}>
                                <ResponsiveContainer width="100%" height="100%">
                                    <ComposedChart data={fcData.chart}>
                                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                                        <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                                        <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}}/>
                                        <Tooltip contentStyle={TOOLTIP_STYLE}/>
                                        <Legend/>
                                        <Area
                                            type="monotone"
                                            dataKey="close"
                                            name="Close"
                                            stroke="#c9a96e"
                                            fill="rgba(201,169,110,0.14)"
                                            strokeWidth={2}
                                        />
                                        <Line
                                            type="monotone"
                                            dataKey="ema20"
                                            name="EMA 20"
                                            stroke="#5b7c99"
                                            dot={false}
                                            strokeWidth={1.5}
                                        />
                                        <Line
                                            type="monotone"
                                            dataKey="ema50"
                                            name="EMA 50"
                                            stroke="#a78bfa"
                                            dot={false}
                                            strokeWidth={1.5}
                                        />
                                        <Line
                                            type="monotone"
                                            dataKey="forecast"
                                            name={`${fcData.horizon_days}-Day Forecast`}
                                            stroke="#34d399"
                                            dot={{r: 6, fill: "#34d399"}}
                                            strokeWidth={2}
                                        />
                                    </ComposedChart>
                                </ResponsiveContainer>
                            </div>

                            <h3 className="panel-label">TOP MODEL DRIVERS (FEATURE IMPORTANCE)</h3>
                            <div
                                style={{
                                    display: "grid",
                                    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                                    gap: "10px",
                                }}
                            >
                                {fcData.importances.map((f) => (
                                    <div key={f.feature} className="kpi-card" style={{padding: "10px 12px"}}>
                                        <div
                                            style={{
                                                display: "flex",
                                                justifyContent: "space-between",
                                                fontSize: "0.82rem",
                                                marginBottom: "6px",
                                            }}
                                        >
                                            <span className="gold">{f.feature}</span>
                                            <span>{f.importance}%</span>
                                        </div>
                                        <div
                                            style={{
                                                height: "5px",
                                                background: "rgba(255,255,255,0.08)",
                                                borderRadius: "3px",
                                            }}
                                        >
                                            <div
                                                style={{
                                                    width: `${Math.min(100, f.importance * 2)}%`,
                                                    height: "100%",
                                                    background: "#c9a96e",
                                                    borderRadius: "3px",
                                                }}
                                            />
                                        </div>
                                    </div>
                                ))}
                            </div>

                            <ForecasterBacktest backtest={fcData.backtest}/>

                            <p className="muted" style={{fontSize: "0.75rem", marginTop: "14px"}}>
                                Note: ML signals are probabilistic research tools based on historical technical
                                indicators—not financial advice.
                            </p>
                        </>
                    )}
                </section>
            )}

            {/* TAB 5: PRIVATE EQUITY QUANT ANALYST CHAT */}
            {activeTab === "chat" && (
                <AnalystChat
                    availableTickers={[
                        ...portfolioCompanies.map(([t]) => t),
                        ...watchlistCompanies.map(([t]) => t),
                    ]}
                />
            )}

            {/* TRADE ORDER MODAL */}
            {tradeModal && (
                <div
                    style={{
                        position: "fixed",
                        inset: 0,
                        background: "rgba(7, 9, 13, 0.84)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        zIndex: 999,
                    }}
                >
                    <div className="hud-panel" style={{width: "380px", maxWidth: "92vw"}}>
                        <div className="news-card-header">
                            <h3 className="gold">TRADE — {tradeModal.name}</h3>
                            <button className="btn-del" onClick={() => setTradeModal(null)}>✕</button>
                        </div>
                        <p className="muted" style={{fontSize: "0.78rem"}}>ISIN: {tradeModal.isin}</p>

                        <div className="toggle-row" style={{marginBottom: "12px"}}>
                            <button
                                className={tradeModal.side === "buy" ? "active" : ""}
                                onClick={() => setTradeModal({...tradeModal, side: "buy"})}
                            >
                                BUY
                            </button>
                            <button
                                className={tradeModal.side === "sell" ? "active" : ""}
                                onClick={() => setTradeModal({...tradeModal, side: "sell"})}
                            >
                                SELL
                            </button>
                        </div>

                        <label className="market-name">ORDER TYPE</label>
                        <select
                            value={tradeModal.orderType}
                            onChange={(e) => setTradeModal({...tradeModal, orderType: e.target.value})}
                        >
                            <option value="limit">LIMIT ORDER</option>
                            <option value="market">MARKET ORDER</option>
                        </select>

                        <label className="market-name">SHARES</label>
                        <input
                            type="number"
                            min="0.0001"
                            step="1"
                            value={tradeModal.size}
                            onChange={(e) => setTradeModal({...tradeModal, size: e.target.value})}
                        />

                        {tradeModal.orderType === "limit" && (
                            <>
                                <label className="market-name">LIMIT PRICE (EUR)</label>
                                <input
                                    type="number"
                                    step="0.01"
                                    value={tradeModal.limitPrice}
                                    onChange={(e) => setTradeModal({...tradeModal, limitPrice: e.target.value})}
                                />
                            </>
                        )}

                        <label
                            style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "8px",
                                marginBottom: "14px",
                                fontSize: "0.82rem",
                            }}
                        >
                            <input
                                type="checkbox"
                                checked={tradeModal.dryRun}
                                onChange={(e) => setTradeModal({...tradeModal, dryRun: e.target.checked})}
                            />
                            DRY RUN (preview only — no real order)
                        </label>

                        <button className="btn-execute" disabled={tradeBusy} onClick={submitTradeOrder}>
                            {tradeBusy
                                ? "SENDING..."
                                : tradeModal.dryRun
                                    ? `PREVIEW ${tradeModal.side.toUpperCase()} ORDER`
                                    : `EXECUTE REAL ${tradeModal.side.toUpperCase()}`}
                        </button>

                        {tradeStatus && <p style={{marginTop: "10px", fontSize: "0.82rem"}}>{tradeStatus}</p>}
                    </div>
                </div>
            )}
        </div>
    );
}