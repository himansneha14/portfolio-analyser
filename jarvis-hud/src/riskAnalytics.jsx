import {useEffect, useState} from "react";
import {
    ResponsiveContainer,
    LineChart,
    Line,
    PieChart,
    Pie,
    Cell,
    XAxis,
    YAxis,
    Tooltip,
    CartesianGrid,
    Legend,
} from "recharts";

const API = "http://localhost:8000/api";
const PIE_COLORS = ["#c9a96e", "#5b7c99", "#34d399", "#8c9bb0", "#a78bfa", "#d97757", "#64748b", "#e5c994"];
const TOOLTIP_STYLE = {
    backgroundColor: "#12151c",
    border: "1px solid rgba(201, 169, 110, 0.45)",
    color: "#f2f4f8",
    borderRadius: "6px",
};

function getRewardVerdict(sharpe) {
    if (sharpe >= 1.5) return {label: "Great reward for the risk", cls: "up"};
    if (sharpe >= 0.8) return {label: "Solid reward for the risk", cls: "up"};
    if (sharpe >= 0.2) return {label: "Okay, a bit bumpy", cls: "gold"};
    return {label: "Lots of stress, low reward", cls: "down"};
}

function getDropVerdict(ddPct) {
    const abs = Math.abs(ddPct);
    if (abs < 10) return {label: "Mild dip", cls: "up"};
    if (abs < 20) return {label: "Normal market swing", cls: "gold"};
    return {label: "Heavy drop", cls: "down"};
}

function getSwingsVerdict(beta) {
    if (beta < 0.85) return {label: "Calmer than market", cls: "up"};
    if (beta <= 1.15) return {label: "Moves with market", cls: "gold"};
    return {label: "Bigger swings than market", cls: "down"};
}

export default function RiskAnalytics() {
    const [benchmark, setBenchmark] = useState("URTH");
    const [period, setPeriod] = useState("1y");
    const [riskData, setRiskData] = useState(null);
    const [exposure, setExposure] = useState(null);
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        setLoading(true);
        fetch(`${API}/portfolio/risk-benchmark?benchmark=${encodeURIComponent(benchmark)}&period=${period}`)
            .then((r) => r.json())
            .then((d) => setRiskData(d))
            .catch(() => setRiskData({ok: false, error: "Could not reach /api/portfolio/risk-benchmark"}))
            .finally(() => setLoading(false));
    }, [benchmark, period]);

    useEffect(() => {
        fetch(`${API}/portfolio/exposure`)
            .then((r) => r.json())
            .then((d) => setExposure(d))
            .catch(() => {});
    }, []);

    const m = riskData?.metrics;
    const reward = m ? getRewardVerdict(m.sharpe) : null;
    const drop = m ? getDropVerdict(m.max_drawdown_pct) : null;
    const swings = m ? getSwingsVerdict(m.beta) : null;

    return (
        <div style={{marginTop: "28px", borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: "22px"}}>
            <div className="section-header-row" style={{marginBottom: "14px"}}>
                <div>
                    <h3 className="section-heading">How Your Portfolio Handles Risk</h3>
                    <p className="muted" style={{margin: "4px 0 0", fontSize: "0.82rem"}}>
                        Plain-English health check compared against a global market benchmark.
                    </p>
                </div>
                <div style={{display: "flex", gap: "8px", flexWrap: "wrap"}}>
                    <select
                        style={{width: "auto", marginBottom: 0}}
                        value={benchmark}
                        onChange={(e) => setBenchmark(e.target.value)}
                    >
                        <option value="URTH">Compare vs: MSCI World</option>
                        <option value="^GSPC">Compare vs: S&amp;P 500</option>
                        <option value="^NSEI">Compare vs: NIFTY 50</option>
                        <option value="^GDAXI">Compare vs: DAX</option>
                    </select>
                    <div className="period-pills">
                        {["3mo", "6mo", "1y", "2y"].map((p) => (
                            <button
                                key={p}
                                className={`period-pill ${period === p ? "active" : ""}`}
                                onClick={() => setPeriod(p)}
                            >
                                {p.toUpperCase()}
                            </button>
                        ))}
                    </div>
                </div>
            </div>

            {loading && <p className="muted">Checking your portfolio risk &amp; benchmark...</p>}
            {riskData && !riskData.ok && <p className="down">{riskData.error}</p>}

            {riskData?.ok && m && (
                <>
                    <div className="kpi-row">
                        {/* Reward vs Stress (Sharpe / Sortino) */}
                        <div className="kpi-card">
                            <div className="market-name">Reward for the Stress</div>
                            <div className={`market-val ${reward.cls}`} style={{fontSize: "1.35rem"}}>
                                {reward.label}
                            </div>
                            <div className="muted" style={{fontSize: "0.78rem", marginTop: "6px"}}>
                                Sharpe <strong>{m.sharpe}</strong> • Downside-only (Sortino) <strong>{m.sortino}</strong>
                            </div>
                        </div>

                        {/* Worst Drop (Max Drawdown) */}
                        <div className="kpi-card">
                            <div className="market-name">Biggest Temporary Drop</div>
                            <div className={`market-val ${drop.cls}`} style={{fontSize: "1.35rem"}}>
                                {m.max_drawdown_pct}%
                            </div>
                            <div className="muted" style={{fontSize: "0.78rem", marginTop: "6px"}}>
                                {drop.label} — worst peak-to-bottom dip in this period.
                            </div>
                        </div>

                        {/* Realistic Bad Day (Daily VaR 95%) */}
                        <div className="kpi-card">
                            <div className="market-name">Typical &ldquo;Bad Day&rdquo;</div>
                            <div className="market-val down" style={{fontSize: "1.35rem"}}>
                                {m.var_95_eur.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR
                            </div>
                            <div className="muted" style={{fontSize: "0.78rem", marginTop: "6px"}}>
                                ({m.var_95_pct}%) — 19 out of 20 days are better than this.
                            </div>
                        </div>

                        {/* Beat Market + Drama Level (Alpha / Beta) */}
                        <div className="kpi-card">
                            <div className="market-name">Vs. {riskData.benchmark_name}</div>
                            <div
                                className={`market-val ${m.alpha_pct >= 0 ? "up" : "down"}`}
                                style={{fontSize: "1.35rem"}}
                            >
                                {m.alpha_pct >= 0 ? "Beating market" : "Trailing market"} ({m.alpha_pct >= 0 ? "+" : ""}
                                {m.alpha_pct}%)
                            </div>
                            <div className="muted" style={{fontSize: "0.78rem", marginTop: "6px"}}>
                                {swings.label} (Beta {m.beta}).
                            </div>
                        </div>
                    </div>

                    <div style={{marginBottom: "10px"}}>
                        <h4 className="panel-label" style={{marginBottom: "4px"}}>
                            If you invested €100 at the start
                        </h4>
                        <p className="muted" style={{margin: 0, fontSize: "0.8rem"}}>
                            Tracks how €100 in your portfolio compares to €100 in {riskData.benchmark_name}.
                        </p>
                    </div>

                    <div style={{width: "100%", height: "340px", marginBottom: "28px"}}>
                        <ResponsiveContainer width="100%" height="100%">
                            <LineChart data={riskData.series}>
                                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                                <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                                <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}} unit="€"/>
                                <Tooltip
                                    formatter={(val, name) => [`€${Number(val).toFixed(2)}`, name]}
                                    contentStyle={TOOLTIP_STYLE}
                                />
                                <Legend/>
                                <Line
                                    type="monotone"
                                    dataKey="portfolio"
                                    name="Your Portfolio"
                                    stroke="#c9a96e"
                                    strokeWidth={2}
                                    dot={false}
                                />
                                <Line
                                    type="monotone"
                                    dataKey="benchmark"
                                    name={riskData.benchmark_name}
                                    stroke="#5b7c99"
                                    strokeWidth={1.8}
                                    dot={false}
                                />
                            </LineChart>
                        </ResponsiveContainer>
                    </div>
                </>
            )}

            {exposure?.ok && (
                <>
                    <h3 className="panel-label" style={{marginBottom: "14px"}}>Where Your Money Actually Sits</h3>
                    <div style={{display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "18px"}}>
                        {[
                            {title: "By Industry", data: exposure.sectors},
                            {title: "By Country", data: exposure.countries},
                            {title: "By Currency", data: exposure.currencies},
                        ].map((bucket) => (
                            <div key={bucket.title} className="kpi-card">
                                <div className="market-name" style={{marginBottom: "8px"}}>{bucket.title}</div>
                                <div style={{width: "100%", height: "210px"}}>
                                    <ResponsiveContainer width="100%" height="100%">
                                        <PieChart>
                                            <Pie
                                                data={bucket.data}
                                                dataKey="pct"
                                                nameKey="name"
                                                cx="50%"
                                                cy="50%"
                                                innerRadius="46%"
                                                outerRadius="78%"
                                                paddingAngle={2}
                                            >
                                                {bucket.data.map((entry, idx) => (
                                                    <Cell key={entry.name} fill={PIE_COLORS[idx % PIE_COLORS.length]}/>
                                                ))}
                                            </Pie>
                                            <Tooltip
                                                formatter={(val, name) => [`${val}%`, name]}
                                                contentStyle={TOOLTIP_STYLE}
                                            />
                                        </PieChart>
                                    </ResponsiveContainer>
                                </div>
                            </div>
                        ))}
                    </div>
                </>
            )}
        </div>
    );
}