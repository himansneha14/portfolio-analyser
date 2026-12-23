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

    return (
        <div style={{marginTop: "28px", borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: "22px"}}>
            <div className="section-header-row" style={{marginBottom: "14px"}}>
                <h3 className="section-heading">RISK ANALYTICS &amp; BENCHMARK (BASE 100)</h3>
                <div style={{display: "flex", gap: "8px", flexWrap: "wrap"}}>
                    <select
                        style={{width: "auto", marginBottom: 0}}
                        value={benchmark}
                        onChange={(e) => setBenchmark(e.target.value)}
                    >
                        <option value="URTH">MSCI World (URTH)</option>
                        <option value="^GSPC">S&amp;P 500 (^GSPC)</option>
                        <option value="^NSEI">NIFTY 50 (^NSEI)</option>
                        <option value="^GDAXI">DAX (^GDAXI)</option>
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

            {loading && <p className="muted">Computing risk metrics &amp; benchmark overlay...</p>}
            {riskData && !riskData.ok && <p className="down">{riskData.error}</p>}

            {riskData?.ok && (
                <>
                    <div className="kpi-row">
                        <div className="kpi-card">
                            <div className="market-name">SORTINO / SHARPE</div>
                            <div className="market-val" style={{fontSize: "1.35rem"}}>
                                {riskData.metrics.sortino} / {riskData.metrics.sharpe}
                            </div>
                        </div>
                        <div className="kpi-card">
                            <div className="market-name">MAX DRAWDOWN</div>
                            <div className="market-val down" style={{fontSize: "1.35rem"}}>
                                {riskData.metrics.max_drawdown_pct}%
                            </div>
                        </div>
                        <div className="kpi-card">
                            <div className="market-name">DAILY VaR (95%)</div>
                            <div className="market-val down" style={{fontSize: "1.35rem"}}>
                                {riskData.metrics.var_95_pct}%
                            </div>
                            <div className="muted" style={{fontSize: "0.76rem"}}>
                                {riskData.metrics.var_95_eur.toLocaleString("de-DE", {minimumFractionDigits: 2})} EUR
                            </div>
                        </div>
                        <div className="kpi-card">
                            <div className="market-name">ALPHA / BETA</div>
                            <div
                                className={`market-val ${riskData.metrics.alpha_pct >= 0 ? "up" : "down"}`}
                                style={{fontSize: "1.35rem"}}
                            >
                                {riskData.metrics.alpha_pct >= 0 ? "+" : ""}
                                {riskData.metrics.alpha_pct}% / β {riskData.metrics.beta}
                            </div>
                        </div>
                    </div>

                    <div style={{width: "100%", height: "340px", marginBottom: "28px"}}>
                        <ResponsiveContainer width="100%" height="100%">
                            <LineChart data={riskData.series}>
                                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                                <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                                <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}}/>
                                <Tooltip contentStyle={TOOLTIP_STYLE}/>
                                <Legend/>
                                <Line
                                    type="monotone"
                                    dataKey="portfolio"
                                    name="Portfolio"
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
                    <h3 className="panel-label" style={{marginBottom: "14px"}}>EXPOSURE BREAKDOWN</h3>
                    <div style={{display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "18px"}}>
                        {[
                            {title: "SECTOR", data: exposure.sectors},
                            {title: "COUNTRY", data: exposure.countries},
                            {title: "CURRENCY", data: exposure.currencies},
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