import {
    ResponsiveContainer,
    LineChart,
    Line,
    XAxis,
    YAxis,
    Tooltip,
    CartesianGrid,
    Legend,
} from "recharts";

const TOOLTIP_STYLE = {
    backgroundColor: "#12151c",
    border: "1px solid rgba(201, 169, 110, 0.45)",
    color: "#f2f4f8",
    borderRadius: "6px",
};

export default function ForecasterBacktest({backtest}) {
    if (!backtest?.equity_curve?.length) return null;

    return (
        <div style={{marginTop: "28px", borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: "20px"}}>
            <div className="section-header-row" style={{marginBottom: "14px"}}>
                <h3 className="section-heading">
                    BACKTEST EQUITY CURVE (20% HOLDOUT • BASE 100 • {backtest.fee_bps ?? 10} BPS FEE/TRADE)
                </h3>
            </div>

            <div style={{width: "100%", height: "320px", marginBottom: "22px"}}>
                <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={backtest.equity_curve}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)"/>
                        <XAxis dataKey="date" stroke="#667085" tick={{fontSize: 11}}/>
                        <YAxis domain={["auto", "auto"]} stroke="#667085" tick={{fontSize: 11}}/>
                        <Tooltip contentStyle={TOOLTIP_STYLE}/>
                        <Legend/>
                        <Line
                            type="monotone"
                            dataKey="xgboost"
                            name="XGBoost Strategy (Net)"
                            stroke="#c9a96e"
                            strokeWidth={2.2}
                            dot={false}
                        />
                        <Line
                            type="monotone"
                            dataKey="sma_cross"
                            name="SMA/EMA 20-50 Crossover"
                            stroke="#a78bfa"
                            strokeWidth={1.6}
                            dot={false}
                        />
                        <Line
                            type="monotone"
                            dataKey="buy_hold"
                            name="Buy & Hold (Baseline)"
                            stroke="#5b7c99"
                            strokeWidth={1.8}
                            strokeDasharray="4 3"
                            dot={false}
                        />
                    </LineChart>
                </ResponsiveContainer>
            </div>

            <h3 className="panel-label" style={{marginBottom: "10px"}}>
                ENSEMBLE &amp; BASELINE COMPARISON
            </h3>
            <div style={{overflowX: "auto"}}>
                <table className="hud-table">
                    <thead>
                    <tr>
                        <th>MODEL / STRATEGY</th>
                        <th>DIRECTIONAL ACC.</th>
                        <th>TOTAL RETURN</th>
                        <th>MAX DRAWDOWN</th>
                        <th>SHARPE</th>
                        <th>TRADES</th>
                    </tr>
                    </thead>
                    <tbody>
                    {backtest.comparison.map((row) => (
                        <tr key={row.model}>
                            <td><strong className="gold">{row.model}</strong></td>
                            <td>{row.accuracy_pct}%</td>
                            <td className={row.total_return_pct >= 0 ? "up" : "down"} style={{fontWeight: 600}}>
                                {row.total_return_pct >= 0 ? "+" : ""}{row.total_return_pct}%
                            </td>
                            <td className="down">{row.max_drawdown_pct}%</td>
                            <td>{row.sharpe}</td>
                            <td>{row.trades}</td>
                        </tr>
                    ))}
                    </tbody>
                </table>
            </div>
        </div>
    );
}