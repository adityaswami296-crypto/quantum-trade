"""QUANTUM TRADE: paper trading, intraday scanner and long-term analysis (simulation only)."""
import io
import logging
import math
import re
import warnings
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

START_CASH = 1_000_000.0
GREEN, RED, AMBER, CYAN = "#00f58c", "#ff3b6b", "#ffc247", "#38d9ff"
DEFAULTS = {
    "NIFTY": "^NSEI", "JIOFIN": "JIOFIN.NS", "RELIANCE": "RELIANCE.NS",
    "SUNPHARMA": "SUNPHARMA.NS", "BTC": "BTC-USD", "ETH": "ETH-USD", "AAPL": "AAPL",
}
NSE_CSV = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
FALLBACK = {
    "RELIANCE": "Reliance Industries", "TCS": "Tata Consultancy Services",
    "HDFCBANK": "HDFC Bank", "ICICIBANK": "ICICI Bank", "INFY": "Infosys",
    "SBIN": "State Bank of India", "BHARTIARTL": "Bharti Airtel", "ITC": "ITC",
    "LT": "Larsen & Toubro", "HINDUNILVR": "Hindustan Unilever",
    "SUNPHARMA": "Sun Pharmaceutical", "JIOFIN": "Jio Financial Services",
    "MARUTI": "Maruti Suzuki", "BAJFINANCE": "Bajaj Finance", "ASIANPAINT": "Asian Paints",
}

st.set_page_config(page_title="QUANTUM TRADE", page_icon="⚡", layout="wide",
                   initial_sidebar_state="collapsed")

# Plain string (not an f-string), so single CSS braces are correct here.
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;700&display=swap');
.stApp {background:#000; color:#e6f1ff;}
header[data-testid="stHeader"] {background:transparent;}
.block-container {padding:3rem 1rem 2rem; max-width:1500px;}
h1,h2,h3,.num,.stButton button {font-family:'Chakra Petch',sans-serif !important;}
.brand {font:700 1.7rem 'Chakra Petch',sans-serif; color:#00f58c; text-shadow:0 0 14px #00f58c66;}
.metrics {display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin:8px 0 16px;}
.metrics.three {grid-template-columns:repeat(3,minmax(0,1fr));}
.metrics.two {grid-template-columns:repeat(2,minmax(0,1fr));}
.card {background:#080d12; border:1px solid #1c2b38; border-radius:6px; padding:12px; margin-bottom:8px;}
.card small {color:#8ba3b8;}
.num {font-size:1.25rem; font-weight:700; overflow-wrap:anywhere;}
.stButton button {width:100%; min-height:46px; background:#080d12; color:#e6f1ff; border:1px solid #2a4054;}
.st-key-buy button {background:#00f58c; color:#00150b; border:0; min-height:56px; font-weight:700;}
.st-key-sell button {background:#ff3b6b; color:#1c0008; border:0; min-height:56px; font-weight:700;}
label, div[role="radiogroup"] p, [data-testid="stWidgetLabel"] p {color:#e6f1ff !important;}
@media (max-width:768px) {
  .block-container {padding:3rem .6rem 2rem;}
  .metrics, .metrics.three {grid-template-columns:repeat(2,minmax(0,1fr));}
  .num {font-size:1rem;}
  [data-testid="stHorizontalBlock"] {flex-wrap:wrap !important;}
  [data-testid="stColumn"] {min-width:100% !important; flex:1 1 100% !important;}
  .st-key-quick [data-testid="stHorizontalBlock"],
  .st-key-trade [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important;}
  .st-key-quick [data-testid="stColumn"],
  .st-key-trade [data-testid="stColumn"] {min-width:0 !important; flex:1 1 0 !important;}
}
</style>
""", unsafe_allow_html=True)


def grid(cards, cls=""):
    """cards: list of (label, value, colour)."""
    body = "".join(f'<div class="card"><small>{a}</small><div class="num" style="color:{c}">{b}</div></div>'
                   for a, b, c in cards)
    st.markdown(f'<div class="metrics {cls}">{body}</div>', unsafe_allow_html=True)

@st.cache_data(ttl=60, show_spinner=False)
def history(symbol, interval="5m"):
  period = {"5m": "5d", "15m": "1mo", "1d": "1y"}[interval]
  try:
    df = yf.Ticker(symbol).history(period=period, interval=interval)
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if not df.empty and df.index.tz is not None:
      df.index = df.index.tz_localize(None)
    return df
  except Exception:
    return pd.DataFrame()
# ---------- Data ----------
@st.cache_data(ttl=60, show_spinner=False)
def raw_daily(symbol):
  """Unadjusted daily bars, for the OHLC bar."""
  try:
    df = yf.Ticker(symbol).history(
        period="1mo", interval="1d", auto_adjust=False
    )
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if not df.empty and df.index.tz is not None:
      df.index = df.index.tz_localize(None)
    return df
  except Exception:
    return pd.DataFrame()


@st.cache_data(ttl=86400, show_spinner=False)
def download_nse():
    res = requests.get(NSE_CSV, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
    res.raise_for_status()
    return parse_nse(io.StringIO(res.text))


def parse_nse(source):
    df = pd.read_csv(source)
    df.columns = df.columns.str.strip()
    return dict(zip(df["SYMBOL"].str.strip(), df["NAME OF COMPANY"].str.strip()))


@st.cache_data(ttl=900, show_spinner=False)
def nse_list():
    try:
        return download_nse(), "official NSE list"
    except Exception:
        pass
    try:
        return parse_nse(Path(__file__).with_name("EQUITY_L.csv")), "local EQUITY_L.csv"
    except Exception:
        return FALLBACK, "small built-in fallback list"


@st.cache_data(ttl=21600, show_spinner=False)
def long_history(symbol):
    try:
        return yf.Ticker(symbol).history(period="10y", auto_adjust=True)["Close"].dropna()
    except Exception:
        return pd.Series(dtype=float)


@st.cache_data(ttl=21600, show_spinner=False)
def fundamentals(symbol):
    ticker = yf.Ticker(symbol)
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    try:
        income, balance = ticker.income_stmt, ticker.balance_sheet
    except Exception:
        income, balance = pd.DataFrame(), pd.DataFrame()

    def row(df, name):
        if name not in df.index:
            return []
        return df.loc[name].sort_index(ascending=False).dropna().tolist()

    profit, equity, debt = (row(income, "Net Income"), row(balance, "Stockholders Equity"),
                            row(balance, "Total Debt"))
    roe = info.get("returnOnEquity")
    if roe is None and profit and equity and equity[0] > 0:
        roe = profit[0] / equity[0]
    de = info.get("debtToEquity")
    de = de / 100 if de is not None else None  # Yahoo reports a percentage
    if de is None and debt and equity and equity[0] > 0:
        de = debt[0] / equity[0]
    if len(profit) > 1 and profit[1] > 0:
        growth, basis = profit[0] / profit[1] - 1, "latest year"
    else:
        growth, basis = info.get("earningsGrowth"), "quarter, year on year"
    return {"type": info.get("quoteType"), "sector": info.get("sector"),
            "pe": info.get("trailingPE"), "eps": info.get("trailingEps"),
            "cap": info.get("marketCap"), "high": info.get("fiftyTwoWeekHigh"),
            "low": info.get("fiftyTwoWeekLow"), "roe": roe, "de": de,
            "growth": growth, "basis": basis}


@st.cache_data(ttl=3600, show_spinner=False)
def currency_of(symbol):
    if symbol.endswith((".NS", ".BO", "-INR")) or symbol in ("^NSEI", "^BSESN", "^NSEBANK"):
        return "INR"
    if symbol.endswith("-USD"):
        return "USD"
    try:
        return yf.Ticker(symbol).fast_info["currency"]
    except Exception:
        return None


def last_price(symbol):
    df = history(symbol)
    if df.empty:
        df = history(symbol, "1d")
    return None if df.empty else float(df["Close"].iloc[-1])


def inr_rate(symbol):
    cur = currency_of(symbol)
    if cur in (None, "INR"):
        return 1.0 if cur == "INR" else None
    pence = cur == "GBp"
    rate = last_price(f"{'GBP' if pence else cur}INR=X")
    return rate / 100 if rate and pence else rate


def price_inr(symbol):
    price, rate = last_price(symbol), inr_rate(symbol)
    return price * rate if price and rate else None


# ---------- Scanner ----------
def analyse(symbol):
    df = history(symbol).copy()
    if not df.empty:
        now = pd.Timestamp.now(tz=df.index.tz)
        if now < df.index[-1] + pd.Timedelta(minutes=5):
            df = df.iloc[:-1]  # skip the candle that is still forming
    if len(df) < 30:
        return None
    close = df["Close"]
    ema = close.ewm(span=9, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
    rsi = 100 - 100 / (1 + gain / loss) if loss else (100.0 if gain else 50.0)
    avg_vol = df["Volume"].iloc[-21:-1].mean()
    vol = float(df["Volume"].iloc[-1] / avg_vol) if avg_vol > 0 else None
    price = float(close.iloc[-1])
    above = price > ema.iloc[-1]
    age = pd.Timestamp.now(tz=df.index.tz) - df.index[-1]

    if age > pd.Timedelta(minutes=25):
        verdict, why = "HOLD", "Market closed or data delayed"
    elif above and 50 <= rsi <= 70 and vol is not None and vol > 1.2:
        verdict, why = "BUY SETUP", "Above EMA-9, healthy RSI, volume spike"
    elif rsi > 75 or (not above and rsi < 50):
        verdict, why = "AVOID", "Overbought" if rsi > 75 else "Weak trend and momentum"
    else:
        verdict, why = "HOLD", "No volume data" if vol is None else "Conditions not aligned"
    return {"verdict": verdict, "why": why, "entry": price, "target": price * 1.015,
            "stop": price * 0.993, "rsi": float(rsi), "vol": vol,
            "time": df.index[-1].strftime("%d %b %H:%M IST")}


def send_telegram(name, r, currency):
    try:
        token = st.secrets.get("TELEGRAM_TOKEN")
        chat = st.secrets.get("TELEGRAM_CHAT_ID")
    except Exception:
        return "not configured"
    if not token or not chat:
        return "not configured"
    text = (f"⚡ QUANTUM TRADE: BUY SETUP\n{name}\n"
            f"Entry: {r['entry']:,.2f} {currency}\n"
            f"Target (+1.5%): {r['target']:,.2f}\nStop (-0.7%): {r['stop']:,.2f}\n"
            f"RSI {r['rsi']:.1f} | Volume {r['vol']:.1f}x\nCandle: {r['time']}\n"
            "Paper trading signal, not advice.")
    try:
        res = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                            json={"chat_id": chat, "text": text}, timeout=8)
        return "sent" if res.ok else "failed"
    except requests.RequestException:
        return "failed"  # never display the exception: it can contain the token


# ---------- Long-term analysis ----------
def window_stats(close, years):
    """Returns (series, CAGR, max drawdown), or None if history is too short."""
    if close.empty:
        return None
    start = close.index[-1] - pd.DateOffset(years=years)
    if close.index[0] > start + pd.Timedelta(days=15):
        return None
    part = close[close.index >= start]
    span = (part.index[-1] - part.index[0]).days / 365.25
    cagr = (part.iloc[-1] / part.iloc[0]) ** (1 / span) - 1
    return part, cagr, (part / part.cummax() - 1).min()


def long_term_verdict(f, five):
    checks, score, used = [], 0, 0

    def check(label, value, good, bad, shown):
        nonlocal score, used
        if value is None or pd.isna(value):
            checks.append(f"➖ {label}: no data")
            return
        used += 1
        point = 1 if good(value) else -1 if bad(value) else 0
        score += point
        checks.append(f"{ {1: '✅', 0: '➖', -1: '⚠️'}[point]} {label}: {shown(value)}")

    pct = lambda v: f"{v:.1%}"
    check("5Y CAGR (good ≥12%, weak <6%)", five and five[1], lambda v: v >= .12, lambda v: v < .06, pct)
    check("5Y max drawdown (good above -35%, weak below -55%)", five and five[2],
          lambda v: v > -.35, lambda v: v < -.55, pct)
    if f["eps"] is not None and f["eps"] < 0:
        check("Trailing earnings", f["eps"], lambda v: False, lambda v: True, lambda v: "loss-making")
    else:
        check("P/E (good ≤30, expensive >50)", f["pe"], lambda v: 0 < v <= 30,
              lambda v: v > 50, lambda v: f"{v:.1f}")
    check("ROE (good ≥15%, weak <8%)", f["roe"], lambda v: v >= .15, lambda v: v < .08, pct)
    if f["sector"] == "Financial Services":
        checks.append("➖ Debt-to-equity: not scored for financial companies")
    else:
        check("Debt-to-equity (good ≤0.8, high >1.5)", f["de"], lambda v: 0 <= v <= .8,
              lambda v: v > 1.5 or v < 0, lambda v: f"{v:.2f}")
    check("Profit growth (good ≥10%, weak <0%)", f["growth"], lambda v: v >= .10, lambda v: v < 0, pct)

    if used < 4:
        return "Neutral", AMBER, "Too little data for a firm view.", checks
    if score <= -1:
        return "Cautious", RED, "Weak points outweigh strengths for long-term holding.", checks
    if score >= 3 and five:
        return "Bullish", GREEN, "Looks good on these rules for long-term study.", checks
    note = "Less than 5 years of history, so not rated Bullish." if not five else "Mixed picture."
    return "Neutral", AMBER, note, checks


def show_details(name, symbol):
    close, f = long_history(symbol), fundamentals(symbol)
    stats = {years: window_stats(close, years) for years in (5, 10)}
    for years, tab in zip(stats, st.tabs(["5 years", "10 years"])):
        with tab:
            if stats[years] is None:
                st.info(f"{years} years of price history is not available for {name}.")
                continue
            part, cagr, drawdown = stats[years]
            total = part.iloc[-1] / part.iloc[0] - 1
            grid([("CAGR", f"{cagr:.1%}", GREEN if cagr >= 0 else RED),
                  ("Total return", f"{total:.0%}", GREEN if total >= 0 else RED),
                  ("Max drawdown", f"{drawdown:.1%}", RED)], "three")
            fig = go.Figure([
                go.Scatter(x=part.index, y=(part / part.iloc[0] - 1) * 100,
                           name="Return %", line=dict(color=CYAN)),
                go.Scatter(x=part.index, y=(part / part.cummax() - 1) * 100,
                           name="Drawdown %", line=dict(color=RED), fill="tozeroy")])
            fig.update_layout(template="plotly_dark", height=320, paper_bgcolor="#000",
                              plot_bgcolor="#000", margin=dict(l=0, r=0, t=10, b=0),
                              legend=dict(orientation="h", y=1.12),
                              xaxis=dict(fixedrange=True), yaxis=dict(fixedrange=True))
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False},
                            key=f"long_{years}")

    fmt = lambda v, spec: "N/A" if v is None or pd.isna(v) else format(v, spec)
    cap = f["cap"]
    if cap:
        cur = currency_of(symbol)
        cap = f"₹{cap / 1e7:,.0f} Cr" if cur == "INR" else f"{cap / 1e9:,.1f} B {cur or ''}"
    grid([("P/E (trailing)", fmt(f["pe"], ".1f"), CYAN), ("Market cap", cap or "N/A", CYAN),
          ("ROE", fmt(f["roe"], ".1%"), CYAN), ("52W high", fmt(f["high"], ",.2f"), GREEN),
          ("52W low", fmt(f["low"], ",.2f"), RED), ("Debt-to-equity", fmt(f["de"], ".2f"), CYAN),
          (f"Profit growth ({f['basis']})", fmt(f["growth"], ".1%"), CYAN)], "three")

    if f["type"] != "EQUITY":
        st.info("No long-term verdict: it applies only to company shares with available data, "
                "not indices, crypto or funds.")
        return
    verdict, color, summary, checks = long_term_verdict(f, stats[5])
    st.markdown(f'<div class="card" style="border-color:{color}"><div class="num" style="color:{color}">'
                f'{verdict}</div>{summary}</div>', unsafe_allow_html=True)
    for line in checks:
        st.write(line)
    st.caption("Educational simulation only, not investment advice. Past returns do not predict "
               "future returns. Check figures against company filings.")


# ---------- State and actions ----------
ss = st.session_state
ss.setdefault("cash", START_CASH)
ss.setdefault("positions", {})
ss.setdefault("trades", [])
ss.setdefault("watch", dict(DEFAULTS))
ss.setdefault("alerted", set())


def select_symbol(sym, name):
    name = next((n for n, s in ss.watch.items() if s == sym), name)
    ss.watch[name] = sym
    ss.selected = name


def pick_nse():
    if ss.nse_pick:
        select_symbol(f"{ss.nse_pick}.NS", ss.nse_pick)
        ss.nse_pick = None


def add_symbol():
    sym = ss.new_symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.^=&-]{1,20}", sym) or last_price(sym) is None:
        ss.flash = ("error", "No data for that symbol. Check the Yahoo Finance ticker.")
        return
    select_symbol(sym, sym)
    ss.new_symbol = ""


def set_qty(key, value):
    ss[key] = value


def trade(side, symbol, key, price):
    qty = ss[key]
    pos = ss.positions.get(symbol, {"qty": 0, "avg": 0.0})
    if qty <= 0:
        ss.flash = ("error", "Enter a quantity above zero.")
        return
    value = qty * price
    if side == "BUY":
        if value > ss.cash + 0.01:
            ss.flash = ("error", "Not enough cash for this order.")
            return
        total = pos["qty"] + qty
        ss.positions[symbol] = {"qty": total, "avg": (pos["qty"] * pos["avg"] + value) / total}
        ss.cash -= value
    else:
        if qty > pos["qty"] + 1e-8:
            ss.flash = ("error", "You can only sell what you hold (no short selling).")
            return
        left = round(pos["qty"] - qty, 6)
        if left > 0:
            ss.positions[symbol] = {"qty": left, "avg": pos["avg"]}
        else:
            ss.positions.pop(symbol, None)
        ss.cash += value
    ss.trades.insert(0, {"Time": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%d %b %H:%M:%S"),
                         "Side": side, "Symbol": symbol, "Qty": qty, "Price ₹": round(price, 2)})
    ss.flash = ("success", f"{side} {qty:g} {symbol} filled at ₹{price:,.2f}")


def reset_account():
    ss.cash, ss.positions, ss.trades = START_CASH, {}, []


# ---------- Header and metrics ----------
st.markdown('<div class="brand">QUANTUM TRADE</div>', unsafe_allow_html=True)
prices = {s: price_inr(s) for s in ss.positions}
holdings = sum(p["qty"] * (prices[s] or p["avg"]) for s, p in ss.positions.items())
portfolio = ss.cash + holdings
pnl = portfolio - START_CASH
tone = GREEN if pnl >= 0 else RED
grid([("Cash balance", f"₹{ss.cash:,.0f}", CYAN), ("Portfolio value", f"₹{portfolio:,.0f}", CYAN),
      ("Total P&L", f"₹{pnl:+,.0f}", tone), ("Return", f"{pnl / START_CASH:+.2%}", tone)])
if any(v is None for v in prices.values()):
    st.warning("Some holdings have no live price and are shown at cost.")
if "flash" in ss:
    kind, message = ss.pop("flash")
    getattr(st, kind)(message)

companies, source = nse_list()
st.selectbox("Search NSE stocks by company or symbol", sorted(companies), index=None,
             format_func=lambda s: f"{s} | {companies[s]}", placeholder="Type e.g. Tata or INFY",
             key="nse_pick", on_change=pick_nse)
st.caption(f"{len(companies):,} stocks from the {source}")

left, mid, right = st.columns([1, 2.3, 1.1])

# ---------- Watchlist ----------
with left:
    st.subheader("Watchlist")
    name = st.radio("Symbol", list(ss.watch), key="selected", label_visibility="collapsed")
    symbol = ss.watch[name]
    st.text_input("Add Yahoo ticker", key="new_symbol", placeholder="e.g. TSLA")
    st.button("Add symbol", on_click=add_symbol)
    st.button("Refresh prices", on_click=st.cache_data.clear)

# ---------- OHLC, chart and verdict ----------
with mid:
    st.subheader(f"{name} ({symbol})")
    company = companies.get(symbol.removesuffix(".NS")) if symbol.endswith(".NS") else None
    if company:
        st.caption(company)
    daily = raw_daily(symbol)
    if len(daily) < 2:
        st.warning("OHLC data is unavailable for this symbol.")
    else:
        today, previous = daily.iloc[-1], daily["Close"].iloc[-2]
        is_today = daily.index[-1].date() == pd.Timestamp.now(tz=daily.index.tz).date()
        grid([("Previous close", f"{previous:,.2f}", CYAN),
              ("Today's open" if is_today else "Session open", f"{today['Open']:,.2f}",
               GREEN if today["Open"] >= previous else RED),
              ("Day high", f"{today['High']:,.2f}", GREEN),
              ("Day low", f"{today['Low']:,.2f}", RED)], "two")
        st.caption(f"Session of {daily.index[-1]:%d %b %Y}")

    a, b = st.columns(2)
    tf = a.radio("Timeframe", ["5m", "15m", "1d"], horizontal=True)
    style = b.radio("Chart", ["Candles", "Line"], horizontal=True)
    df = history(symbol, tf)
    if df.empty:
        st.error("No chart data. The ticker may be delisted, or Yahoo is unavailable. Try Refresh.")
    else:
        ema = df["Close"].ewm(span=9, adjust=False).mean()
        idx = df.index if (tf == "1d" or df.index.tz is None) else df.index.tz_convert("Asia/Kolkata")
        x = idx.strftime("%d %b %y" if tf == "1d" else "%d %b %H:%M")
        view = slice(-120, None)
        if style == "Candles":
            main = go.Candlestick(x=x[view], open=df["Open"][view], high=df["High"][view],
                                  low=df["Low"][view], close=df["Close"][view], name="Price",
                                  increasing_line_color=GREEN, decreasing_line_color=RED)
        else:
            main = go.Scatter(x=x[view], y=df["Close"][view], name="Price", line=dict(color=CYAN))
        fig = go.Figure([main, go.Scatter(x=x[view], y=ema[view], name="EMA-9",
                                          line=dict(color=AMBER, width=1.5))])
        fig.update_layout(template="plotly_dark", height=420, paper_bgcolor="#000",
                          plot_bgcolor="#000", margin=dict(l=0, r=0, t=10, b=0),
                          dragmode="pan", legend=dict(orientation="h", y=1.08),
                          xaxis=dict(type="category", nticks=5, rangeslider_visible=False),
                          yaxis=dict(side="right", gridcolor="#14202b", fixedrange=True))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    r = analyse(symbol)
    if r is None:
        st.info("Not enough 5-minute data for a verdict.")
    else:
        color = {"BUY SETUP": GREEN, "AVOID": RED, "HOLD": AMBER}[r["verdict"]]
        vol = f"{r['vol']:.1f}x" if r["vol"] is not None else "n/a"
        label = "Entry" if r["verdict"] == "BUY SETUP" else "Reference entry"
        st.markdown(
            f'<div class="card" style="border-color:{color}"><div class="num" style="color:{color}">'
            f'{r["verdict"]}</div>{escape(r["why"])}<br>{label} <b>{r["entry"]:,.2f}</b><br>'
            f'<span style="color:{GREEN}">Target {r["target"]:,.2f} (+1.5%)</span><br>'
            f'<span style="color:{RED}">Stop-loss {r["stop"]:,.2f} (-0.7%)</span><br>'
            f'<small>RSI {r["rsi"]:.1f}, volume {vol}, candle {r["time"]}</small></div>',
            unsafe_allow_html=True)

# ---------- Order panel ----------
with right:
    st.subheader("Order panel")
    price = price_inr(symbol)
    if price is None:
        st.error("Trading is unavailable: no price or exchange rate.")
    else:
        crypto = symbol.endswith(("-USD", "-INR"))
        key = f"qty_{symbol}"
        ss.setdefault(key, 0.0 if crypto else 1)
        held = ss.positions.get(symbol, {"qty": 0})["qty"]
        st.markdown(f'<div class="card"><small>Market price</small><div class="num">₹{price:,.2f}</div>'
                    f'<small>You hold {held:g}</small></div>', unsafe_allow_html=True)
        if r is None or r["why"].startswith("Market closed"):
            st.caption("Price may be stale. Paper orders fill at the last available price.")
        st.number_input("Quantity", min_value=0.0 if crypto else 0,
                        step=0.001 if crypto else 1, format="%.6f" if crypto else "%d", key=key)
        st.caption("Quick size (share of cash, for buying)")
        with st.container(key="quick"):
            for col, (text, part) in zip(st.columns(3), [("25%", .25), ("50%", .5), ("MAX", 1)]):
                raw = ss.cash * part / price
                size = math.floor(raw * 1e6) / 1e6 if crypto else math.floor(raw)
                col.button(text, on_click=set_qty, args=(key, size))
        st.button("Fill quantity held", on_click=set_qty, args=(key, held), disabled=not held)
        st.caption(f"Order value: ₹{ss[key] * price:,.2f}")
        with st.container(key="trade"):
            buy, sell = st.columns(2)
            buy.button("BUY", key="buy", on_click=trade, args=("BUY", symbol, key, price))
            sell.button("SELL", key="sell", on_click=trade, args=("SELL", symbol, key, price))

# ---------- Long-term details (below the order panel) ----------
with st.expander("Details (5-10 Yr Analysis)"):
    if st.toggle("Load analysis", key="show_details"):
        with st.spinner("Loading long-term data..."):
            show_details(name, symbol)

# ---------- Scanner ----------
st.subheader("Intraday scanner")
if st.button("AUTO SCAN NOW", type="primary"):
    history.clear()
    rows, statuses = [], []
    with st.spinner("Scanning watchlist..."):
        for n, s in ss.watch.items():
            try:
                res = analyse(s)
                if res is None:
                    rows.append({"Symbol": n, "Verdict": "NO DATA"})
                    continue
                rows.append({"Symbol": n, "Verdict": res["verdict"], "Entry": round(res["entry"], 2),
                             "Target": round(res["target"], 2), "Stop": round(res["stop"], 2),
                             "RSI": round(res["rsi"], 1), "Candle": res["time"]})
                alert_id = (s, res["time"])
                if res["verdict"] == "BUY SETUP" and alert_id not in ss.alerted:
                    status = send_telegram(n, res, currency_of(s))
                    statuses.append(f"{n}: Telegram {status}")
                    if status == "sent":
                        ss.alerted.add(alert_id)
            except Exception:
                rows.append({"Symbol": n, "Verdict": "ERROR"})
    ss.scan = (rows, statuses)

if "scan" in ss:
    rows, statuses = ss.scan
    matches = [x["Symbol"] for x in rows if x["Verdict"] == "BUY SETUP"]
    if matches:
        st.success("Buy setups: " + ", ".join(matches))
    else:
        st.info("No buy setups in this scan.")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    for status in statuses:
        st.caption(status)

# ---------- Positions ----------
with st.expander("Positions and trade history"):
    if ss.positions:
        st.dataframe(pd.DataFrame([
            {"Symbol": s, "Qty": p["qty"], "Avg ₹": round(p["avg"], 2),
             "P&L ₹": round(((price_inr(s) or p["avg"]) - p["avg"]) * p["qty"], 2)}
            for s, p in ss.positions.items()]), hide_index=True, width="stretch")
    else:
        st.write("No open positions. Place a BUY order to start.")
    if ss.trades:
        st.dataframe(pd.DataFrame(ss.trades), hide_index=True, width="stretch")
    st.button("Reset paper account", on_click=reset_account)

st.caption("Simulation only, not financial advice. Yahoo data can be delayed. "
           "No brokerage, taxes or slippage are applied.")