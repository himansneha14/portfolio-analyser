import json
import os
import csv
import re
from typing import Optional
from urllib.parse import quote_plus
import numpy as np
import pandas as pd
import pandas_ta_classic as ta
import yfinance as yf
import feedparser
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from ollama import chat
from xgboost import XGBClassifier, XGBRegressor
from sklearn.metrics import accuracy_score, mean_absolute_error
from pypfopt import EfficientFrontier, expected_returns, risk_models
from chatBot import router as chatbot_router
from bonds import router as bonds_router
from india import router as india_router
from analytics import router as analytics_router


class TradeOrderRequest(BaseModel):
    isin: str
    side: str                      # "buy" or "sell"
    size: float                    # number of shares
    order_type: str = "limit"      # "limit" or "market"
    limit_price: Optional[float] = None
    dry_run: bool = True           # SAFETY: defaults to preview only


class AddAssetRequest(BaseModel):
    query: str
    region: str = ""
    target: str = "Watchlist"
    is_country: bool = False


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chatbot_router)
app.include_router(bonds_router)
app.include_router(india_router)
app.include_router(analytics_router)

# Always lock watchlist.json and tr_portfolio.json to the exact same folder as apiBackend.py
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WATCHLIST_FILE = os.path.join(BASE_DIR, "watchlist.json")
TR_PORTFOLIO_FILE = os.path.join(BASE_DIR, "tr_portfolio.json")

DEFAULT_PORTFOLIO = {
    "SAP.DE": {"name": "SAP SE", "region": "Germany", "keywords": ["sap", "software"], "category": "Portfolio"},
    "ALV.DE": {"name": "Allianz SE", "region": "Germany", "keywords": ["allianz", "versicherung"], "category": "Portfolio"},
    "INCRDFIN.NS": {"name": "InCred Holdings", "region": "India", "keywords": ["incred", "nbfc", "ipo"], "category": "Portfolio"},
}

MAJOR_MARKETS = {
    "^GDAXI": {"name": "DAX (Germany)", "type": "index"},
    "^GSPC": {"name": "S&P 500 (USA)", "type": "index"},
    "^IXIC": {"name": "NASDAQ (USA)", "type": "index"},
    "^NSEI": {"name": "Nifty 50 (India)", "type": "index"},
    "^BSESN": {"name": "Sensex (India)", "type": "index"},
    "^FTSE": {"name": "FTSE 100 (UK)", "type": "index"},
    "^N225": {"name": "Nikkei 225 (Japan)", "type": "index"},
    "EURUSD=X": {"name": "EUR / USD", "type": "fx"},
    "EURINR=X": {"name": "EUR / INR", "type": "fx"},
    "INR=X": {"name": "USD / INR", "type": "fx"},
}

MARKET_UNIVERSE = {
    # Broad & Defensive ETFs / Commodities / Bonds
    "VWCE.DE": "Vanguard FTSE All-World",
    "EUNL.DE": "iShares Core MSCI World",
    "SGLD.L": "Invesco Physical Gold",
    "AGGH.DE": "iShares Core Global Aggregate Bond",
    # Tech & Semis
    "MSFT": "Microsoft",
    "AVGO": "Broadcom",
    "ASML.AS": "ASML Holding",
    # Healthcare & Consumer Staples (low tech correlation)
    "LLY": "Eli Lilly",
    "NVO": "Novo Nordisk",
    "JNJ": "Johnson & Johnson",
    "KO": "Coca-Cola",
    "PG": "Procter & Gamble",
    # Financials / Industrials / Energy
    "BRK-B": "Berkshire Hathaway",
    "JPM": "JPMorgan Chase",
    "ALV.DE": "Allianz SE",
    "SIE.DE": "Siemens AG",
    "SHEL.L": "Shell",
}

PERIOD_TO_INTERVAL = {
    "1d": "5m",
    "5d": "15m",
    "1mo": "1d",
    "3mo": "1d",
    "6mo": "1d",
    "1y": "1d",
    "5y": "1wk",
    "max": "1mo",
}

COUNTRY_TO_GNEWS = {
    "germany": ("de", "DE", "DE:de"),
    "india": ("en-IN", "IN", "IN:en"),
    "united states": ("en-US", "US", "US:en"),
    "usa": ("en-US", "US", "US:en"),
    "united kingdom": ("en-GB", "GB", "GB:en"),
    "uk": ("en-GB", "GB", "GB:en"),
    "france": ("fr", "FR", "FR:fr"),
    "japan": ("ja", "JP", "JP:ja"),
}

SUFFIX_TO_COUNTRY = {
    ".DE": "Germany", ".NS": "India", ".BO": "India",
    ".L": "United Kingdom", ".PA": "France", ".T": "Japan",
}

ISIN_TO_TICKER = {
    "US0378331005": "AAPL",      # Apple
    "US84615Q1031": "SPCX",      # SpaceX (if tracked)
    "US8740391003": "TSM",       # TSMC (ADR)
    "US02079K3059": "GOOGL",     # Alphabet (A)
    "IE00B3WJKG14": "IITU.L",    # S&P 500 Information Tech USD (Acc)
    "US67066G1040": "NVDA",      # NVIDIA
    "IE000I8KRLL9": "SEMI.AS",   # MSCI Global Semiconductors USD (Acc)
    # Private Equity / unlisted LU funds stay on TR fallback prices
}

ISIN_REGEX = re.compile(r"^[A-Z]{2}[A-Z0-9]{10}$")


def resolve_ticker(isin: str, name: str) -> str:
    """Maps ISIN -> Yahoo Finance ticker via override map, ISIN search, then name search."""
    if isin in ISIN_TO_TICKER:
        return ISIN_TO_TICKER[isin]

    # 1. Try searching by ISIN
    try:
        hits = yf.Search(isin, max_results=1).quotes
        if hits and hits[0].get("symbol"):
            return hits[0]["symbol"]
    except Exception:
        pass

    # 2. Fallback: search by cleaned name (helps for ETFs & mutual funds)
    clean_name = re.sub(r"\(.*?\)", "", name).strip()
    if clean_name:
        try:
            hits = yf.Search(clean_name, max_results=1).quotes
            if hits and hits[0].get("symbol"):
                return hits[0]["symbol"]
        except Exception:
            pass

    return isin


def load_tr_portfolio() -> dict:
    """Loads Trade Republic CSV export (saved as tr_portfolio.json) into the dashboard."""
    if not os.path.exists(TR_PORTFOLIO_FILE):
        print(f"[TR] {TR_PORTFOLIO_FILE} not found — using DEFAULT_PORTFOLIO")
        return DEFAULT_PORTFOLIO.copy()
    try:
        mapped = {}
        with open(TR_PORTFOLIO_FILE, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                isin = (row.get("ISIN") or "").strip()
                name = (row.get("Name") or isin).strip()
                if not isin:
                    continue

                ticker = resolve_ticker(isin, name)

                det_country = "United States"
                for suffix, c_name in SUFFIX_TO_COUNTRY.items():
                    if ticker.endswith(suffix):
                        det_country = c_name
                        break

                shares = float(row.get("quantity") or 0)
                price = float(row.get("price") or 0)
                avg_buy = float(row.get("avgCost") or 0)
                net_value = float(row.get("netValue") or 0)

                mapped[ticker] = {
                    "name": name,
                    "isin": isin,
                    "region": det_country,
                    "keywords": [name.split()[0].lower()],
                    "category": "Portfolio",
                    "shares": shares,
                    "avg_buy": avg_buy,
                    "tr_price": price,
                    "tr_net_value": net_value,
                }

        print(f"[TR] Loaded {len(mapped)} positions from {TR_PORTFOLIO_FILE}")
        return mapped if mapped else DEFAULT_PORTFOLIO.copy()
    except Exception as e:
        print(f"[TR LOAD ERROR] {e}")
        return DEFAULT_PORTFOLIO.copy()


def load_watchlist() -> dict:
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception as e:
            print(f"[WATCHLIST LOAD ERROR] {e}")
            return {}
    return {}


def save_watchlist(data: dict):
    try:
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
    except Exception as e:
        print(f"[WATCHLIST SAVE ERROR] {e}")


def get_live_quote(ticker: str) -> dict:
    """Returns live price, currency, and daily % change for a stock, index, or FX pair."""
    if ISIN_REGEX.match(ticker.upper()):
        return {"price": None, "currency": "EUR", "change_pct": None}

    try:
        t = yf.Ticker(ticker)
        price = None
        prev_close = None
        currency = ""

        # Try fast_info attributes first
        try:
            fi = t.fast_info
            price = getattr(fi, "last_price", None)
            prev_close = getattr(fi, "previous_close", None)
            currency = getattr(fi, "currency", "") or ""
        except Exception:
            pass

        # Reliable fallback using recent daily history
        if price is None or prev_close is None:
            hist = t.history(period="5d")
            if not hist.empty:
                closes = hist["Close"].dropna()
                if len(closes) >= 1:
                    price = float(closes.iloc[-1])
                if len(closes) >= 2:
                    prev_close = float(closes.iloc[-2])

        change_pct = None
        if isinstance(price, (int, float)) and isinstance(prev_close, (int, float)) and prev_close != 0:
            change_pct = round(((price - prev_close) / prev_close) * 100, 2)

        return {
            "price": round(float(price), 4 if "=X" in ticker else 2) if isinstance(price, (int, float)) else None,
            "currency": currency,
            "change_pct": change_pct,
        }
    except Exception as e:
        print(f"[QUOTE ERROR] {ticker}: {e}")
        return {"price": None, "currency": "", "change_pct": None}


def attach_prices(assets: dict) -> dict:
    enriched = {}
    for ticker, info in assets.items():
        item = dict(info)
        if not info.get("is_macro_only"):
            item.update(get_live_quote(ticker))
        enriched[ticker] = item
    return enriched


def fetch_google_news(query: str, region: str, max_results: int = 4) -> list[dict]:
    hl, gl, ceid = COUNTRY_TO_GNEWS.get(region.lower(), ("en-US", "US", "US:en"))
    encoded_q = quote_plus(f"{query} when:7d")
    url = f"https://news.google.com/rss/search?q={encoded_q}&hl={hl}&gl={gl}&ceid={ceid}"

    items = []
    try:
        feed = feedparser.parse(url)
        for entry in feed.entries[:max_results]:
            items.append({
                "title": entry.get("title", ""),
                "source": entry.get("source", {}).get("title", "Google News"),
                "published": entry.get("published", ""),
                "link": entry.get("link", ""),
            })
    except Exception as e:
        print(f"[GNEWS ERROR] {query}: {e}")
    return items


def fetch_yfinance_news(ticker: str, max_results: int = 3) -> list[dict]:
    if ISIN_REGEX.match(ticker.upper()):
        return []
    items = []
    try:
        for entry in (yf.Ticker(ticker).news or [])[:max_results]:
            content = entry.get("content", {}) or entry
            items.append({
                "title": content.get("title", ""),
                "source": (content.get("provider") or {}).get("displayName", "Yahoo Finance"),
                "published": content.get("pubDate", ""),
                "link": (content.get("canonicalUrl") or {}).get("url", ""),
            })
    except Exception as e:
        print(f"[YF NEWS ERROR] {ticker}: {e}")
    return [i for i in items if i["title"]]


portfolio_state = load_tr_portfolio()
watchlist_state = load_watchlist()


@app.get("/api/markets")
def get_markets():
    """Returns live values for major global stock exchanges and FX pairs."""
    result = {}
    for ticker, meta in MAJOR_MARKETS.items():
        quote = get_live_quote(ticker)
        result[ticker] = {**meta, **quote}
    return {"markets": result}


@app.get("/api/chart/{ticker}")
def get_stock_chart(ticker: str, period: str = "1mo"):
    """Returns historical price points for a stock, index, or FX pair."""
    clean_period = period.lower() if period.lower() in PERIOD_TO_INTERVAL else "1mo"
    if ISIN_REGEX.match(ticker.upper()):
        return {"ticker": ticker, "period": clean_period, "points": []}
    interval = PERIOD_TO_INTERVAL[clean_period]
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period=clean_period, interval=interval)
        if hist.empty:
            return {"ticker": ticker, "period": clean_period, "points": []}

        points = []
        for idx, row in hist.iterrows():
            fmt = "%H:%M" if clean_period == "1d" else "%Y-%m-%d"
            if clean_period == "5d":
                fmt = "%m-%d %H:%M"
            points.append({
                "date": idx.strftime(fmt),
                "close": round(float(row["Close"]), 4 if "=X" in ticker else 2),
            })
        return {"ticker": ticker, "period": clean_period, "points": points}
    except Exception as e:
        print(f"[CHART ERROR] {ticker}: {e}")
        return {"ticker": ticker, "period": clean_period, "points": []}


def _get_benchmark_ticker(symbol: str) -> str:
    if symbol.endswith((".NS", ".BO")):
        return "^NSEI"
    if symbol.endswith(".DE"):
        return "^GDAXI"
    if symbol.endswith(".L"):
        return "^FTSE"
    if symbol.endswith(".T"):
        return "^N225"
    return "^GSPC"


def build_backtest_comparison(test_df: pd.DataFrame, y_test_dir, xgb_pred_dir, fee_bps: float = 10.0) -> dict:
    """Computes Base-100 holdout equity curves (net of fees/spread) and strategy comparison metrics."""
    if test_df is None or len(test_df) < 2:
        return {"fee_bps": fee_bps, "equity_curve": [], "comparison": []}

    fee = fee_bps / 10000.0
    close = test_df["Close"].astype(float).values
    dates = [d.strftime("%Y-%m-%d") for d in test_df.index]

    daily_ret = np.zeros(len(close))
    daily_ret[1:] = (close[1:] / close[:-1]) - 1.0

    xgb_sig = np.asarray(xgb_pred_dir, dtype=float)
    naive_sig = np.ones(len(close), dtype=float)

    if "ema_20" in test_df.columns and "ema_50" in test_df.columns:
        sma_fast = test_df["ema_20"].bfill().ffill().values
        sma_slow = test_df["ema_50"].bfill().ffill().values
    else:
        s = test_df["Close"].astype(float)
        sma_fast = s.rolling(20, min_periods=1).mean().values
        sma_slow = s.rolling(50, min_periods=1).mean().values
    sma_sig = (sma_fast > sma_slow).astype(float)

    def _run_curve(sig):
        pos = np.zeros(len(sig))
        pos[1:] = sig[:-1]  # trade executed on next bar (no lookahead)
        turnover = np.abs(np.diff(pos, prepend=0.0))
        strat_ret = pos * daily_ret - turnover * fee
        equity = np.cumprod(1.0 + strat_ret) * 100.0
        peak = np.maximum.accumulate(equity)
        max_dd = float(np.min((equity / peak) - 1.0) * 100.0)
        tot_ret = float((equity[-1] / 100.0 - 1.0) * 100.0)
        std = float(np.std(strat_ret))
        sharpe = float((np.mean(strat_ret) / std) * np.sqrt(252)) if std > 1e-9 else 0.0
        trades = int(np.sum(turnover > 0))
        return equity, round(tot_ret, 2), round(max_dd, 2), round(sharpe, 2), trades

    xgb_eq, xgb_ret, xgb_dd, xgb_sh, xgb_tr = _run_curve(xgb_sig)
    bh_eq, bh_ret, bh_dd, bh_sh, _ = _run_curve(naive_sig)
    sma_eq, sma_ret, sma_dd, sma_sh, sma_tr = _run_curve(sma_sig)

    y_true = np.asarray(y_test_dir, dtype=int)
    xgb_acc = round(float(np.mean(xgb_sig.astype(int) == y_true) * 100.0), 1)
    sma_acc = round(float(np.mean(sma_sig.astype(int) == y_true) * 100.0), 1)
    naive_acc = round(float(np.mean(naive_sig.astype(int) == y_true) * 100.0), 1)

    equity_curve = [
        {
            "date": dates[i],
            "xgboost": round(float(xgb_eq[i]), 2),
            "buy_hold": round(float(bh_eq[i]), 2),
            "sma_cross": round(float(sma_eq[i]), 2),
        }
        for i in range(len(dates))
    ]

    comparison = [
        {
            "model": "XGBoost (Net of Fees)",
            "accuracy_pct": xgb_acc,
            "total_return_pct": xgb_ret,
            "max_drawdown_pct": xgb_dd,
            "sharpe": xgb_sh,
            "trades": xgb_tr,
        },
        {
            "model": "SMA/EMA 20-50 Crossover",
            "accuracy_pct": sma_acc,
            "total_return_pct": sma_ret,
            "max_drawdown_pct": sma_dd,
            "sharpe": sma_sh,
            "trades": sma_tr,
        },
        {
            "model": "Naive Buy & Hold (Always UP)",
            "accuracy_pct": naive_acc,
            "total_return_pct": bh_ret,
            "max_drawdown_pct": bh_dd,
            "sharpe": bh_sh,
            "trades": 1,
        },
    ]

    return {
        "fee_bps": fee_bps,
        "equity_curve": equity_curve,
        "comparison": comparison,
    }


def make_ipo_safe_features(df: pd.DataFrame, bench_df: pd.DataFrame) -> pd.DataFrame:
    """Short-window, relative features that work for newly listed IPOs (as few as 10 trading days)."""
    out = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    out.index = pd.to_datetime(out.index).tz_localize(None)

    bench = bench_df[["Close"]].rename(columns={"Close": "bench_close"}).copy()
    bench.index = pd.to_datetime(bench.index).tz_localize(None)
    out = out.join(bench, how="left")
    out["bench_close"] = out["bench_close"].ffill().bfill()

    ipo_open = float(out["Open"].iloc[0]) if float(out["Open"].iloc[0]) > 0 else float(out["Close"].iloc[0])
    out["days_since_ipo"] = np.arange(1, len(out) + 1)
    out["ret_since_ipo"] = out["Close"] / ipo_open - 1.0

    out["ret_1d"] = out["Close"].pct_change(1)
    out["ret_3d"] = out["Close"].pct_change(3)
    out["ret_5d"] = out["Close"].pct_change(5)
    out["intraday_range"] = (out["High"] - out["Low"]) / (out["Open"] + 1e-9)
    out["vol_5d"] = out["ret_1d"].rolling(5, min_periods=2).std()

    out["bench_ret_5d"] = out["bench_close"].pct_change(5)
    out["excess_ret_5d"] = out["ret_5d"] - out["bench_ret_5d"]

    first_5_vol = float(out["Volume"].iloc[:5].median())
    out["vol_vs_ipo_median"] = out["Volume"] / max(first_5_vol, 1.0)
    return out


@app.get("/api/predict/{ticker}")
def predict_stock(ticker: str, horizon: int = 5):
    """
    Trains regularized XGBoost on 5y pandas-ta-classic indicators for mature stocks.
    Automatically falls back to IPO-safe short-window features when history < 200 days.
    """
    symbol = ticker.strip().upper()
    if ISIN_REGEX.match(symbol):
        return {"ok": False, "error": "Cannot forecast a raw ISIN. Use a Yahoo Finance ticker."}

    horizon = max(1, min(horizon, 20))

    try:
        hist = yf.Ticker(symbol).history(period="5y", interval="1d")
        if hist.empty or len(hist) < 10:
            return {"ok": False, "error": f"Not enough historical data for {symbol} (need at least 10 trading days)."}

        is_ipo_mode = len(hist) < 200
        quote = get_live_quote(symbol)
        try:
            info = yf.Ticker(symbol).info
            name = info.get("shortName") or info.get("longName") or symbol
        except Exception:
            name = symbol

        # =====================================================================
        # BRANCH A: IPO / LOW-HISTORY MODE (10 to 199 trading days)
        # =====================================================================
        if is_ipo_mode:
            bench_ticker = _get_benchmark_ticker(symbol)
            bench_hist = yf.Ticker(bench_ticker).history(period="1y", interval="1d")
            if bench_hist.empty:
                return {"ok": False, "error": f"Could not load benchmark {bench_ticker} for IPO mode."}

            df = make_ipo_safe_features(hist, bench_hist)
            eff_horizon = min(horizon, max(1, len(df) // 5))
            df["target_ret"] = df["Close"].pct_change(eff_horizon).shift(-eff_horizon)
            df["target_dir"] = (df["target_ret"] > 0).astype(int)

            feature_cols = [
                "days_since_ipo", "ret_since_ipo", "ret_1d", "ret_3d", "ret_5d",
                "intraday_range", "vol_5d", "bench_ret_5d", "excess_ret_5d", "vol_vs_ipo_median",
            ]
            latest_features = df[feature_cols].dropna().iloc[[-1]]
            latest_row = df.loc[latest_features.index[0]]
            train_df = df.dropna(subset=feature_cols + ["target_ret", "target_dir"]).copy()

            if len(train_df) < 5:
                return {"ok": False, "error": f"Insufficient clean rows ({len(train_df)}) for IPO forecast."}

            split_idx = max(1, int(len(train_df) * 0.8))
            X, y_dir, y_ret = train_df[feature_cols], train_df["target_dir"], train_df["target_ret"]
            X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
            yd_train, yd_test = y_dir.iloc[:split_idx], y_dir.iloc[split_idx:]
            yr_train, yr_test = y_ret.iloc[:split_idx], y_ret.iloc[split_idx:]
            test_df = train_df.iloc[split_idx:]

            baseline_up_pct = round(float(yd_test.mean()) * 100, 1) if len(yd_test) else round(float(y_dir.mean()) * 100, 1)

            clf = XGBClassifier(
                n_estimators=30, max_depth=2, learning_rate=0.05,
                min_child_weight=3, reg_lambda=8.0,
                subsample=0.8, colsample_bytree=0.8, random_state=42, eval_metric="logloss",
            )
            reg = XGBRegressor(
                n_estimators=30, max_depth=2, learning_rate=0.05,
                min_child_weight=3, reg_lambda=8.0,
                subsample=0.8, colsample_bytree=0.8, random_state=42,
            )

            clf.fit(X_train, yd_train)
            reg.fit(X_train, yr_train)
            xgb_pred_dir = clf.predict(X_test) if len(yd_test) else np.array([])
            test_acc = float(accuracy_score(yd_test, xgb_pred_dir)) if len(yd_test) else 0.5
            test_mae = float(mean_absolute_error(yr_test, reg.predict(X_test))) if len(yr_test) else 0.0
            backtest = build_backtest_comparison(test_df, yd_test, xgb_pred_dir, fee_bps=10.0)

            clf.fit(X, y_dir)
            reg.fit(X, y_ret)

            prob_up = float(clf.predict_proba(latest_features)[0][1])
            pred_ret = float(reg.predict(latest_features)[0])
            last_close = float(latest_row["Close"])
            pred_price = round(last_close * (1 + pred_ret), 2)
            direction = "UP" if prob_up >= 0.5 else "DOWN"
            confidence_pct = round((prob_up if direction == "UP" else (1 - prob_up)) * 100, 1)

            importances = sorted(
                [{"feature": col, "importance": round(float(val) * 100, 1)} for col, val in zip(feature_cols, clf.feature_importances_)],
                key=lambda x: x["importance"], reverse=True,
            )[:6]

            chart_points = [
                {"date": idx.strftime("%Y-%m-%d"), "close": round(float(row["Close"]), 2), "ema20": None, "ema50": None, "forecast": None}
                for idx, row in df.tail(90).iterrows()
            ]
            target_day = (latest_features.index[0] + pd.offsets.BDay(eff_horizon)).strftime("%Y-%m-%d")
            chart_points.append({"date": target_day, "close": None, "ema20": None, "ema50": None, "forecast": pred_price})

            return {
                "ok": True,
                "ticker": symbol,
                "name": name,
                "currency": quote.get("currency") or "USD",
                "horizon_days": eff_horizon,
                "low_history_mode": True,
                "days_listed": int(len(df)),
                "benchmark": bench_ticker,
                "last_close": round(last_close, 2),
                "predicted_date": target_day,
                "direction": direction,
                "prob_up_pct": round(prob_up * 100, 1),
                "confidence_pct": confidence_pct,
                "predicted_return_pct": round(pred_ret * 100, 2),
                "predicted_price": pred_price,
                "test_accuracy_pct": round(test_acc * 100, 1),
                "baseline_up_pct": baseline_up_pct,
                "test_mae_pct": round(test_mae * 100, 2),
                "indicators": {
                    "rsi_14": None,
                    "macd": None,
                    "ema_20": None,
                    "ema_50": None,
                    "excess_ret_5d_pct": round(float(latest_row["excess_ret_5d"]) * 100, 2) if pd.notna(latest_row["excess_ret_5d"]) else None,
                },
                "importances": importances,
                "chart": chart_points,
                "backtest": backtest,
            }

        # =====================================================================
        # BRANCH B: STANDARD MATURE-STOCK MODE (>= 200 trading days)
        # =====================================================================
        df = hist[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.index = pd.to_datetime(df.index).tz_localize(None)

        df["ret_1d"] = df["Close"].pct_change(1)
        df["ret_3d"] = df["Close"].pct_change(3)
        df["ret_5d"] = df["Close"].pct_change(5)
        df["vol_5d"] = df["ret_1d"].rolling(5).std()
        df["vol_10d"] = df["ret_1d"].rolling(10).std()
        df["vol_ratio"] = df["Volume"] / (df["Volume"].rolling(20).mean() + 1e-9)

        df["rsi_14"] = ta.rsi(df["Close"], length=14)
        df["ema_12"] = ta.ema(df["Close"], length=12)
        df["ema_20"] = ta.ema(df["Close"], length=20)
        df["ema_26"] = ta.ema(df["Close"], length=26)
        df["ema_50"] = ta.ema(df["Close"], length=50)
        df["ema_12_26_diff"] = (df["ema_12"] - df["ema_26"]) / (df["Close"] + 1e-9)
        df["price_vs_ema20"] = (df["Close"] - df["ema_20"]) / (df["ema_20"] + 1e-9)
        df["price_vs_ema50"] = (df["Close"] - df["ema_50"]) / (df["ema_50"] + 1e-9)

        macd = ta.macd(df["Close"], fast=12, slow=26, signal=9)
        if macd is not None and not macd.empty:
            df["macd"] = macd.iloc[:, 0]
            df["macd_hist"] = macd.iloc[:, 1]
            df["macd_signal"] = macd.iloc[:, 2]

        bb = ta.bbands(df["Close"], length=20, std=2)
        if bb is not None and not bb.empty:
            bbl, bbm, bbu = bb.iloc[:, 0], bb.iloc[:, 1], bb.iloc[:, 2]
            df["bb_pos"] = (df["Close"] - bbl) / ((bbu - bbl) + 1e-9)

        df["target_ret"] = df["Close"].pct_change(horizon).shift(-horizon)
        df["target_dir"] = (df["target_ret"] > 0).astype(int)

        feature_cols = [
            "ret_1d", "ret_3d", "ret_5d", "vol_5d", "vol_10d", "vol_ratio",
            "rsi_14", "ema_12_26_diff", "price_vs_ema20", "price_vs_ema50",
            "macd", "macd_hist", "macd_signal", "bb_pos",
        ]
        feature_cols = [c for c in feature_cols if c in df.columns]

        latest_features = df[feature_cols].dropna().iloc[[-1]]
        latest_row = df.loc[latest_features.index[0]]

        train_df = df.dropna(subset=feature_cols + ["target_ret", "target_dir"]).copy()
        if len(train_df) < 120:
            return {"ok": False, "error": "Insufficient clean rows after indicator calculation."}

        split_idx = int(len(train_df) * 0.8)
        X, y_dir, y_ret = train_df[feature_cols], train_df["target_dir"], train_df["target_ret"]
        X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
        yd_train, yd_test = y_dir.iloc[:split_idx], y_dir.iloc[split_idx:]
        yr_train, yr_test = y_ret.iloc[:split_idx], y_ret.iloc[split_idx:]
        test_df = train_df.iloc[split_idx:]

        baseline_up_pct = round(float(yd_test.mean()) * 100, 1)

        clf = XGBClassifier(
            n_estimators=60, max_depth=2, learning_rate=0.05,
            min_child_weight=10, reg_lambda=5.0,
            subsample=0.8, colsample_bytree=0.7, random_state=42, eval_metric="logloss",
        )
        clf.fit(X_train, yd_train)
        xgb_pred_dir = clf.predict(X_test)
        test_acc = float(accuracy_score(yd_test, xgb_pred_dir))

        reg = XGBRegressor(
            n_estimators=60, max_depth=2, learning_rate=0.05,
            min_child_weight=10, reg_lambda=5.0,
            subsample=0.8, colsample_bytree=0.7, random_state=42,
        )
        reg.fit(X_train, yr_train)
        test_mae = float(mean_absolute_error(yr_test, reg.predict(X_test)))

        backtest = build_backtest_comparison(test_df, yd_test, xgb_pred_dir, fee_bps=10.0)

        clf.fit(X, y_dir)
        reg.fit(X, y_ret)

        prob_up = float(clf.predict_proba(latest_features)[0][1])
        pred_ret = float(reg.predict(latest_features)[0])
        last_close = float(latest_row["Close"])
        pred_price = round(last_close * (1 + pred_ret), 2)
        direction = "UP" if prob_up >= 0.5 else "DOWN"
        confidence_pct = round((prob_up if direction == "UP" else (1 - prob_up)) * 100, 1)

        importances = sorted(
            [
                {"feature": col, "importance": round(float(val) * 100, 1)}
                for col, val in zip(feature_cols, clf.feature_importances_)
            ],
            key=lambda x: x["importance"],
            reverse=True,
        )[:6]

        recent = df.tail(90).copy()
        chart_points = []
        for idx, row in recent.iterrows():
            chart_points.append({
                "date": idx.strftime("%Y-%m-%d"),
                "close": round(float(row["Close"]), 2),
                "ema20": round(float(row["ema_20"]), 2) if pd.notna(row["ema_20"]) else None,
                "ema50": round(float(row["ema_50"]), 2) if pd.notna(row["ema_50"]) else None,
                "forecast": None,
            })

        target_day = (latest_features.index[0] + pd.offsets.BDay(horizon)).strftime("%Y-%m-%d")
        chart_points.append({
            "date": target_day,
            "close": None,
            "ema20": None,
            "ema50": None,
            "forecast": pred_price,
        })

        return {
            "ok": True,
            "ticker": symbol,
            "name": name,
            "currency": quote.get("currency") or "USD",
            "horizon_days": horizon,
            "low_history_mode": False,
            "last_close": round(last_close, 2),
            "predicted_date": target_day,
            "direction": direction,
            "prob_up_pct": round(prob_up * 100, 1),
            "confidence_pct": confidence_pct,
            "predicted_return_pct": round(pred_ret * 100, 2),
            "predicted_price": pred_price,
            "test_accuracy_pct": round(test_acc * 100, 1),
            "baseline_up_pct": baseline_up_pct,
            "test_mae_pct": round(test_mae * 100, 2),
            "indicators": {
                "rsi_14": round(float(latest_row["rsi_14"]), 1) if pd.notna(latest_row["rsi_14"]) else None,
                "macd": round(float(latest_row["macd"]), 3) if "macd" in latest_row and pd.notna(latest_row["macd"]) else None,
                "ema_20": round(float(latest_row["ema_20"]), 2) if pd.notna(latest_row["ema_20"]) else None,
                "ema_50": round(float(latest_row["ema_50"]), 2) if pd.notna(latest_row["ema_50"]) else None,
            },
            "importances": importances,
            "chart": chart_points,
            "backtest": backtest,
        }
    except Exception as e:
        print(f"[PREDICT ERROR] {symbol}: {e}")
        return {"ok": False, "error": str(e)}


@app.get("/api/assets")
def get_assets():
    """Returns portfolio & watchlist enriched with live stock prices."""
    global watchlist_state
    watchlist_state = load_watchlist()
    return {
        "portfolio": attach_prices(portfolio_state),
        "watchlist": attach_prices(watchlist_state),
    }


@app.post("/api/portfolio/sync-tr")
def sync_tr_portfolio():
    """Reloads tr_portfolio.json without restarting Uvicorn."""
    global portfolio_state
    portfolio_state = load_tr_portfolio()
    return {
        "portfolio": attach_prices(portfolio_state),
        "watchlist": attach_prices(watchlist_state),
    }


@app.post("/api/trade/order")
def place_tr_order(req: TradeOrderRequest):
    """Places a real Trade Republic order (or previews it when dry_run=True)."""
    isin = req.isin.strip().upper()
    side = req.side.lower().strip()
    if side not in ("buy", "sell"):
        return {"ok": False, "error": "side must be 'buy' or 'sell'."}
    if req.size <= 0:
        return {"ok": False, "error": "size must be greater than 0."}
    if req.order_type == "limit" and (req.limit_price is None or req.limit_price <= 0):
        return {"ok": False, "error": "limit_price is required for limit orders."}

    if req.dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "message": f"[DRY RUN] Would {side.upper()} {req.size}x {isin} ({req.order_type}"
                       + (f" @ {req.limit_price} EUR" if req.order_type == "limit" else "")
                       + ")",
        }

    # Lazy import so the backend always boots cleanly even without trapi installed
    try:
        from trapi import TradeRepublic, Blocking
    except ImportError:
        return {
            "ok": False,
            "error": (
                "trapi is not installed in this venv (or exports different names). "
                "Keep DRY RUN enabled, or run: pip install git+https://github.com/LukasRahn/TradeRepublicApi"
            ),
        }

    try:
        tr = Blocking(TradeRepublic(session_file="~/.trapi/session.txt"))
        if not tr.resume():
            return {"ok": False, "error": "TR session expired. Run `trapi login` in terminal."}

        if req.order_type == "limit":
            result = tr.limit_order(
                isin=isin,
                order_type=side,
                size=req.size,
                limit=req.limit_price,
            )
        else:
            result = tr.market_order(
                isin=isin,
                order_type=side,
                size=req.size,
            )
        return {"ok": True, "dry_run": False, "result": result}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/portfolio/overview")
def get_portfolio_overview():
    """Returns Trade Republic holdings with live EUR-converted value, weight %, and P&L."""
    holdings = []
    total_value = 0.0
    total_cost = 0.0

    # 1. Fetch live FX rates once per refresh + currency converter
    eur_usd = get_live_quote("EURUSD=X").get("price") or 1.08
    eur_gbp = get_live_quote("EURGBP=X").get("price") or 0.85
    eur_inr = get_live_quote("EURINR=X").get("price") or 90.0

    def to_eur(amount: float, currency: str) -> float:
        curr = (currency or "EUR").strip()
        curr_up = curr.upper()
        if curr == "GBp" or curr_up == "GBX":  # London pence (1/100 GBP)
            return (amount / 100.0) / eur_gbp
        if curr_up == "GBP":
            return amount / eur_gbp
        if curr_up == "USD":
            return amount / eur_usd
        if curr_up == "INR":
            return amount / eur_inr
        return amount

    for ticker, info in portfolio_state.items():
        if info.get("is_macro_only"):
            continue
        quote = get_live_quote(ticker)
        raw_price = quote.get("price")
        raw_currency = quote.get("currency") or "EUR"
        day_change_pct = quote.get("change_pct")

        # 2. Convert to EUR + 3x sanity guard vs Trade Republic CSV price
        tr_price = info.get("tr_price")
        if raw_price is not None:
            price_eur = to_eur(raw_price, raw_currency)
            if tr_price and tr_price > 0 and (price_eur > tr_price * 3 or price_eur < tr_price / 3):
                print(
                    f"[PRICE SANITY] {ticker}: live={price_eur:.2f} EUR "
                    f"(raw {raw_price} {raw_currency}) vs TR={tr_price:.2f} EUR — using TR price"
                )
                price_eur = tr_price
        else:
            price_eur = tr_price

        shares = float(info.get("shares") or 0)
        avg_buy = float(info.get("avg_buy") or 0)

        # 3. Use price_eur * shares and always output EUR
        value = (
            round(price_eur * shares, 2)
            if (price_eur is not None and shares > 0)
            else round(info.get("tr_net_value") or 0.0, 2)
        )
        cost = round(avg_buy * shares, 2) if (avg_buy > 0 and shares > 0) else 0.0
        pnl = round(value - cost, 2) if cost > 0 else None
        pnl_pct = round(((value - cost) / cost) * 100, 2) if cost > 0 else None

        total_value += value
        total_cost += cost

        holdings.append({
            "ticker": ticker,
            "name": info.get("name", ticker),
            "isin": info.get("isin", ""),
            "shares": round(shares, 4),
            "avg_buy": round(avg_buy, 2) if avg_buy else None,
            "price": round(price_eur, 2) if price_eur is not None else None,
            "currency": "EUR",
            "day_change_pct": day_change_pct,
            "value": value,
            "cost": cost,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
        })

    for h in holdings:
        h["weight_pct"] = round((h["value"] / total_value) * 100, 2) if total_value > 0 else 0.0

    holdings.sort(key=lambda x: x["value"], reverse=True)
    total_pnl = round(total_value - total_cost, 2) if total_cost > 0 else None
    total_pnl_pct = round(((total_value - total_cost) / total_cost) * 100, 2) if total_cost > 0 else None

    return {
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "total_pnl": total_pnl,
        "total_pnl_pct": total_pnl_pct,
        "holdings": holdings,
    }


@app.get("/api/portfolio/analyze")
def analyze_portfolio(risk_free_rate: float = 0.03):
    """Analyzes current TR holdings: Sharpe ratio, volatility, and Max-Sharpe rebalance."""
    tickers = [
        t for t, info in portfolio_state.items()
        if not info.get("is_macro_only") and not ISIN_REGEX.match(t.upper())
    ]
    if len(tickers) < 2:
        return {"ok": False, "error": "Need at least 2 valid tickers in portfolio to analyze."}

    try:
        raw = yf.download(tickers, period="2y", interval="1d", progress=False, threads=False)
        prices = (
            raw["Close"].dropna(how="all")
            if isinstance(raw.columns, pd.MultiIndex)
            else raw[["Close"]].rename(columns={"Close": tickers[0]})
        )
        prices = prices.dropna(axis=1, thresh=int(len(prices) * 0.7)).ffill().dropna()

        valid_tickers = list(prices.columns)
        if len(valid_tickers) < 2:
            return {"ok": False, "error": "Not enough overlapping price history for portfolio tickers."}

        raw_vals = {}
        for t in valid_tickers:
            info = portfolio_state.get(t, {})
            val = float(info.get("tr_net_value") or 0)
            if val <= 0:
                shares = float(info.get("shares") or 0)
                val = shares * float(prices[t].iloc[-1])
            raw_vals[t] = max(val, 0.0)

        total_val = sum(raw_vals.values()) or 1.0
        current_weights = {t: raw_vals[t] / total_val for t in valid_tickers}

        mu = expected_returns.mean_historical_return(prices)
        S = risk_models.CovarianceShrinkage(prices).ledoit_wolf()

        w_vec = np.array([current_weights[t] for t in valid_tickers])
        curr_ret = float(np.dot(w_vec, mu.values))
        curr_vol = float(np.sqrt(np.dot(w_vec.T, np.dot(S.values, w_vec))))
        curr_sharpe = (curr_ret - risk_free_rate) / curr_vol if curr_vol > 0 else 0.0

        ef = EfficientFrontier(mu, S, weight_bounds=(0.0, 0.40))
        ef.max_sharpe(risk_free_rate=risk_free_rate)
        opt_weights = ef.clean_weights()
        opt_ret, opt_vol, opt_sharpe = ef.portfolio_performance(risk_free_rate=risk_free_rate)

        comparison = []
        for t in valid_tickers:
            cw = round(current_weights[t] * 100, 1)
            ow = round(opt_weights.get(t, 0.0) * 100, 1)
            comparison.append({
                "ticker": t,
                "name": portfolio_state.get(t, {}).get("name", t),
                "current_pct": cw,
                "optimal_pct": ow,
                "delta_pct": round(ow - cw, 1),
            })
        comparison.sort(key=lambda x: abs(x["delta_pct"]), reverse=True)

        return {
            "ok": True,
            "current": {
                "expected_return_pct": round(curr_ret * 100, 2),
                "volatility_pct": round(curr_vol * 100, 2),
                "sharpe": round(curr_sharpe, 2),
            },
            "optimal": {
                "expected_return_pct": round(opt_ret * 100, 2),
                "volatility_pct": round(opt_vol * 100, 2),
                "sharpe": round(opt_sharpe, 2),
            },
            "weights": comparison,
        }
    except Exception as e:
        print(f"[ANALYZE ERROR] {e}")
        return {"ok": False, "error": str(e)}


@app.get("/api/portfolio/scan-suggest")
def scan_and_suggest(risk_free_rate: float = 0.03, top_n: int = 5):
    """Scans MARKET_UNIVERSE for low-correlation, high-Sharpe candidates to diversify the depot."""
    held = [
        t for t, info in portfolio_state.items()
        if not info.get("is_macro_only") and not ISIN_REGEX.match(t.upper())
    ]
    candidates = [t for t in MARKET_UNIVERSE.keys() if t not in held]
    all_tickers = list(dict.fromkeys(held + candidates))

    try:
        raw = yf.download(all_tickers, period="2y", interval="1d", progress=False, threads=False)
        prices = raw["Close"].dropna(how="all") if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
        prices = prices.dropna(axis=1, thresh=int(len(prices) * 0.7)).ffill().dropna()

        returns = prices.pct_change().dropna()
        valid_held = [t for t in held if t in returns.columns]
        if not valid_held:
            return {"ok": False, "error": "No valid held tickers available for correlation scan."}

        port_ret_series = returns[valid_held].mean(axis=1)

        suggestions = []
        for t in candidates:
            if t not in returns.columns:
                continue
            r = returns[t]
            ann_ret = float(r.mean() * 252)
            ann_vol = float(r.std() * np.sqrt(252))
            sharpe = (ann_ret - risk_free_rate) / ann_vol if ann_vol > 0 else -99.0
            corr = float(r.corr(port_ret_series))

            score = sharpe - (0.5 * corr)
            suggestions.append({
                "ticker": t,
                "name": MARKET_UNIVERSE[t],
                "ann_return_pct": round(ann_ret * 100, 2),
                "ann_volatility_pct": round(ann_vol * 100, 2),
                "sharpe": round(sharpe, 2),
                "corr_with_portfolio": round(corr, 2),
                "score": round(score, 2),
            })

        suggestions.sort(key=lambda x: x["score"], reverse=True)
        return {"ok": True, "scanned_count": len(suggestions), "suggestions": suggestions[:top_n]}
    except Exception as e:
        print(f"[SCAN SUGGEST ERROR] {e}")
        return {"ok": False, "error": str(e)}


@app.get("/api/search")
def search_ticker(q: str):
    clean = re.sub(r"\(.*?\)", "", q).strip()
    search = yf.Search(clean, max_results=5)
    return {"quotes": [item for item in search.quotes if item.get("symbol")]}


@app.post("/api/assets")
def add_asset(req: AddAssetRequest):
    global watchlist_state
    if req.is_country:
        region = req.query.strip().title()
        key = f"MACRO_{region.upper().replace(' ', '_')}"
        entry = {
            "name": f"{region} Financial Markets",
            "region": region,
            "keywords": [region.lower(), "economy", "stock market"],
            "is_macro_only": True,
            "category": req.target,
        }
    else:
        ticker = req.query.strip().upper()
        det_country = "United States"
        for suffix, c_name in SUFFIX_TO_COUNTRY.items():
            if ticker.endswith(suffix):
                det_country = c_name
                break
        region = req.region.strip().title() or det_country
        try:
            info = yf.Ticker(ticker).info
            name = info.get("shortName") or info.get("longName") or ticker
        except Exception:
            name = ticker
        key = ticker
        entry = {
            "name": name,
            "region": region,
            "keywords": [name.split()[0].lower()],
            "category": req.target,
        }

    if req.target == "Watchlist":
        watchlist_state = load_watchlist()
        watchlist_state[key] = entry
        save_watchlist(watchlist_state)
    else:
        portfolio_state[key] = entry

    return {
        "portfolio": attach_prices(portfolio_state),
        "watchlist": attach_prices(watchlist_state),
    }


@app.delete("/api/assets/{list_type}/{key}")
def delete_asset(list_type: str, key: str):
    global watchlist_state
    clean_key = key.strip()
    if list_type.lower() == "watchlist":
        watchlist_state = load_watchlist()
        if clean_key in watchlist_state:
            del watchlist_state[clean_key]
            save_watchlist(watchlist_state)
            print(f"[WATCHLIST] Permanently deleted: {clean_key}")
    elif list_type.lower() == "portfolio" and clean_key in portfolio_state:
        del portfolio_state[clean_key]

    return {
        "portfolio": attach_prices(portfolio_state),
        "watchlist": attach_prices(watchlist_state),
    }


@app.post("/api/briefing")
def generate_briefing():
    global watchlist_state
    watchlist_state = load_watchlist()
    combined = {**portfolio_state, **watchlist_state}

    # 1. Major Stock Exchanges & Currencies
    markets = {ticker: {**meta, **get_live_quote(ticker)} for ticker, meta in MAJOR_MARKETS.items()}

    # 2. Country / Geopolitics / Macro News (grouped by country)
    COUNTRY_QUERIES = {
        "germany": "Deutschland (Wirtschaft OR EZB OR DAX OR Geopolitik OR Konjunktur)",
        "france": "France (économie OR BCE OR CAC OR géopolitique OR marché)",
        "japan": "日本 (経済 OR 日銀 OR 株式市場 OR 地政学)",
    }

    unique_regions = list(dict.fromkeys(info["region"] for info in combined.values()))
    country_news = {}
    for region in unique_regions:
        q = COUNTRY_QUERIES.get(
            region.lower(),
            f'{region} (economy OR geopolitics OR "central bank" OR market)',
        )
        country_news[region] = fetch_google_news(q, region=region, max_results=3)

    # 3. Pure Company / Corporate News (non-geopolitical) with live stock prices + yfinance fallback
    company_news = {}
    for ticker, info in combined.items():
        if info.get("is_macro_only"):
            continue
        name, region = info["name"], info["region"]
        quote = get_live_quote(ticker)
        short_name = name.split()[0]
        q = f'"{short_name}" (earnings OR revenue OR stock OR results OR dividend)'
        articles = fetch_google_news(q, region=region, max_results=2)
        if len(articles) < 2:
            articles.extend(fetch_yfinance_news(ticker, max_results=2))
        company_news[ticker] = {
            "name": name,
            "region": region,
            "category": info["category"],
            **quote,
            "articles": articles,
        }

    def summarize_articles(label: str, articles: list[dict], kind: str) -> str:
        if not articles:
            print(f"[SKIP] {label}: 0 articles")
            return f"No recent {kind} headlines found for {label}."
        print(f"[LLM START] {label} ({len(articles)} articles)...")
        headlines = "\n".join(f"- [{a['source']}] {a['title']}" for a in articles)
        try:
            res = chat(
                model="llama3.2",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are a Private Equity Quantitative Analyst. Write 2-3 short, original English bullet points "
                            f"synthesizing the key takeaways of these {kind} news items for {label}. "
                            "Translate any non-English text. Do not copy or repeat the article titles."
                        ),
                    },
                    {"role": "user", "content": headlines},
                ],
                options={
                    "temperature": 0.2,
                    "num_ctx": 2048,
                    "num_predict": 300,
                },
            )
            content = (res.message.content or "").strip()
            print(f"[LLM DONE] {label} -> {len(content)} chars")

            if content:
                return content
            return "Model returned an empty response."
        except Exception as e:
            print(f"[LLM ERROR] {label}: {e}")
            return f"LLM Error: {e}"

    for region, articles in country_news.items():
        country_news[region] = {
            "summary": summarize_articles(region, articles, "economics & geopolitics"),
        }

    for ticker, c in company_news.items():
        c["summary"] = summarize_articles(c["name"], c["articles"], "corporate & earnings")
        del c["articles"]

    return {
        "markets": markets,
        "country_news": country_news,
        "company_news": company_news,
    }