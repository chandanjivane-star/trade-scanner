
import streamlit as st
import requests
import pandas as pd
import time

st.set_page_config(page_title="CHANDAN TRADE SCANNER", page_icon="📊", layout="wide")

st.title("📊 CHANDAN TRADE SCANNER")
st.caption("CoinDCX USDT Futures | SMC | Risk Reward")

MIN_SCORE = 70

ACTIVE_URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"
PRICE_URL = "https://public.coindcx.com/market_data/v3/current_prices/futures/rt"
CANDLE_URL = "https://public.coindcx.com/market_data/candlesticks"


def get_json(url, params=None):
    r = requests.get(url, params=params, timeout=25)
    r.raise_for_status()
    return r.json()


def get_price_records(data):
    if isinstance(data, dict):
        for key in ["prices", "data", "result"]:
            if isinstance(data.get(key), (dict, list)):
                data = data[key]
                break

    if isinstance(data, list):
        return {
            str(x.get("pair") or x.get("symbol") or x.get("s")): x
            for x in data if isinstance(x, dict)
        }

    return data if isinstance(data, dict) else {}


def first_value(item, keys, default=0):
    for key in keys:
        if key in item and item[key] is not None:
            return item[key]
    return default


@st.cache_data(ttl=60)
def load_market():
    symbols = get_json(ACTIVE_URL)
    prices_data = get_json(PRICE_URL)

    if not isinstance(symbols, list):
        raise ValueError("CoinDCX instruments response is not a list")

    prices = get_price_records(prices_data)
    rows = []

    for symbol in symbols:
        if not isinstance(symbol, str):
            continue

        item = prices.get(symbol)

        if not isinstance(item, dict):
            continue

        try:
            volume = float(first_value(
                item, ["v", "volume", "vol", "qv", "volume_24h"]
            ))
            last_price = float(first_value(
                item, ["ls", "last_price", "lastPrice", "p", "price"]
            ))
            change = float(first_value(
                item, ["pc", "change_24_hour", "change", "price_change_percent"]
            ))
        except (TypeError, ValueError):
            continue

        if volume > 0 and last_price > 0:
            rows.append({
                "Coin": symbol,
                "24H Volume": volume,
                "Last Price": last_price,
                "24H Change %": change
            })

    if not rows:
        raise ValueError("Futures volume data unavailable")

    return pd.DataFrame(rows).sort_values(
        "24H Volume", ascending=False
    ).reset_index(drop=True)


def get_candles(pair, interval, limit):
    now = int(time.time())
    seconds = interval * 60

    params = {
        "pair": pair,
        "from": now - (limit + 5) * seconds,
        "to": now,
        "resolution": str(interval),
        "pcode": "f"
    }

    data = get_json(CANDLE_URL, params)

    if isinstance(data, dict):
        data = data.get("data", [])

    df = pd.DataFrame(data)
    needed = ["open", "high", "low", "close", "time"]

    if df.empty or not all(c in df.columns for c in needed):
        return pd.DataFrame()

    for col in needed:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=needed)

    if df.empty:
        return pd.DataFrame()

    if df["time"].max() > 1e11:
        df["time"] = df["time"] / 1000

    df = df[df["time"] + seconds <= now]

    return df.sort_values("time").tail(limit).reset_index(drop=True)


def make_15m(df):
    if df.empty:
        return pd.DataFrame()

    temp = df.copy()
    temp["datetime"] = pd.to_datetime(temp["time"], unit="s", utc=True)
    temp = temp.set_index("datetime")

    result = temp.resample("15min").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last"
    }).dropna()

    now = pd.Timestamp.now(tz="UTC")
    result = result[
        result.index + pd.Timedelta(minutes=15) <= now
    ]

    return result.reset_index()


def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def trend(df):
    if len(df) < 25:
        return "INSUFFICIENT DATA"

    e9 = ema(df["close"], 9).iloc[-1]
    e21 = ema(df["close"], 21).iloc[-1]

    if e9 > e21:
        return "BULLISH"
    if e9 < e21:
        return "BEARISH"

    return "SIDEWAYS"


def atr_value(df, period=14):
    if len(df) < period + 1:
        return 0

    prev = df["close"].shift(1)

    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev).abs(),
        (df["low"] - prev).abs()
    ], axis=1).max(axis=1)

    return float(tr.tail(period).mean())


def structure(df):
    if len(df) < 20:
        return "NO BREAK"

    highs = []
    lows = []

    for i in range(2, len(df) - 2):
        if df["high"].iloc[i] == df["high"].iloc[i-2:i+3].max():
            highs.append(df["high"].iloc[i])

        if df["low"].iloc[i] == df["low"].iloc[i-2:i+3].min():
            lows.append(df["low"].iloc[i])

    if not highs or not lows:
        return "NO BREAK"

    close = df["close"].iloc[-1]
    old_trend = trend(df.iloc[:-1])

    if close > highs[-1]:
        return "BULLISH CHOCH" if old_trend == "BEARISH" else "BULLISH BOS"

    if close < lows[-1]:
        return "BEARISH CHOCH" if old_trend == "BULLISH" else "BEARISH BOS"

    return "NO BREAK"


def liquidity_sweep(df):
    if len(df) < 12:
        return "NONE"

    last = df.iloc[-1]
    previous = df.iloc[-11:-1]

    high = previous["high"].max()
    low = previous["low"].min()

    if last["high"] > high and last["close"] < high:
        return "BEARISH SWEEP"

    if last["low"] < low and last["close"] > low:
        return "BULLISH SWEEP"

    return "NONE"


def fvg(df):
    if len(df) < 3:
        return "NONE"

    first = df.iloc[-3]
    last = df.iloc[-1]

    if last["low"] > first["high"]:
        return "BULLISH FVG"

    if last["high"] < first["low"]:
        return "BEARISH FVG"

    return "NONE"


def order_block(df):
    if len(df) < 6:
        return "NONE"

    recent = df.iloc[-6:-1]
    last = df.iloc[-1]

    for i in range(len(recent) - 1, -1, -1):
        candle = recent.iloc[i]

        if candle["close"] < candle["open"] and last["close"] > candle["high"]:
            return "BULLISH OB"

        if candle["close"] > candle["open"] and last["close"] < candle["low"]:
            return "BEARISH OB"

    return "NONE"


def pullback_entry(df):
    if len(df) < 30:
        return "WAIT", "NO ENTRY"

    temp = df.copy()
    temp["ema9"] = ema(temp["close"], 9)

    direction = trend(temp)
    last = temp.iloc[-1]
    previous = temp.iloc[-6:-1]

    if direction == "BULLISH":
        touched = (
            (previous["low"] <= previous["ema9"]) |
            (previous["close"] <= previous["ema9"])
        ).any()

        if touched and last["close"] > last["ema9"] and last["close"] > last["open"]:
            return "LONG", "PULLBACK"

    if direction == "BEARISH":
        touched = (
            (previous["high"] >= previous["ema9"]) |
            (previous["close"] >= previous["ema9"])
        ).any()

        if touched and last["close"] < last["ema9"] and last["close"] < last["open"]:
            return "SHORT", "PULLBACK"

    return "WAIT", "NO ENTRY"


def quality_score(direction, t1, t15, t5, struct, sweep, gap, ob, entry):
    wanted = "BULLISH" if direction == "LONG" else "BEARISH"

    wanted_struct = (
        ["BULLISH BOS", "BULLISH CHOCH"] if direction == "LONG"
        else ["BEARISH BOS", "BEARISH CHOCH"]
    )

    wanted_sweep = "BULLISH SWEEP" if direction == "LONG" else "BEARISH SWEEP"
    wanted_gap = "BULLISH FVG" if direction == "LONG" else "BEARISH FVG"
    wanted_ob = "BULLISH OB" if direction == "LONG" else "BEARISH OB"

    score = 0

    if t1 == wanted:
        score += 15
    if t15 == wanted:
        score += 15
    if t5 == wanted:
        score += 10
    if struct in wanted_struct:
        score += 20
    if sweep == wanted_sweep:
        score += 20
    if gap == wanted_gap:
        score += 5
    if ob == wanted_ob:
        score += 5
    if entry == direction:
        score += 10

    return score


def risk_levels(df, direction, atr):
    entry = float(df["close"].iloc[-1])
    recent = df.tail(10)

    if direction == "LONG":
        sl = min(float(recent["low"].min()), entry - 1.5 * atr)
        risk = entry - sl

        if risk <= 0:
            return None

        return {
            "Entry": entry,
            "Stop Loss": sl,
            "Target 1 (1:2)": entry + 2 * risk,
            "Target 2 (1:3)": entry + 3 * risk,
            "Target 3 (1:4)": entry + 4 * risk,
            "Risk per unit": risk
        }

    sl = max(float(recent["high"].max()), entry + 1.5 * atr)
    risk = sl - entry

    if risk <= 0:
        return None

    return {
        "Entry": entry,
        "Stop Loss": sl,
        "Target 1 (1:2)": entry - 2 * risk,
        "Target 2 (1:3)": entry - 3 * risk,
        "Target 3 (1:4)": entry - 4 * risk,
        "Risk per unit": risk
    }


def scan_coin(pair):
    df5 = get_candles(pair, 5, 288)
    df1h = get_candles(pair, 60, 72)

    if len(df5) < 30 or len(df1h) < 25:
        return None

    df15 = make_15m(df5)

    if len(df15) < 25:
        return None

    t1 = trend(df1h)
    t15 = trend(df15)
    t5 = trend(df5)

    entry, entry_type = pullback_entry(df5)

    struct = structure(df15)
    sweep = liquidity_sweep(df15)
    gap = fvg(df5)
    ob = order_block(df5)

    long_score = quality_score(
        "LONG", t1, t15, t5,
        struct, sweep, gap, ob, entry
    )

    short_score = quality_score(
        "SHORT", t1, t15, t5,
        struct, sweep, gap, ob, entry
    )

    if long_score > short_score:
        bias = "LONG BIAS"
        best_score = long_score
        direction = "LONG"
    elif short_score > long_score:
        bias = "SHORT BIAS"
        best_score = short_score
        direction = "SHORT"
    else:
        bias = "NEUTRAL"
        best_score = long_score
        direction = "WAIT"

    aligned = (
        (direction == "LONG" and t1 == t15 == t5 == "BULLISH" and entry == "LONG")
        or
        (direction == "SHORT" and t1 == t15 == t5 == "BEARISH" and entry == "SHORT")
    )

    final_signal = "WAIT"

    if aligned and best_score >= MIN_SCORE:
        final_signal = direction

    levels = {
        "Entry": None,
        "Stop Loss": None,
        "Target 1 (1:2)": None,
        "Target 2 (1:3)": None,
        "Target 3 (1:4)": None,
        "Risk per unit": None
    }

    if final_signal in ["LONG", "SHORT"]:
        atr = atr_value(df5)

        if atr > 0:
            calculated = risk_levels(df5, final_signal, atr)

            if calculated:
                levels = calculated
            else:
                final_signal = "WAIT"
        else:
            final_signal = "WAIT"

    reason = "Trend/entry not aligned or score below 70"

    if final_signal in ["LONG", "SHORT"]:
        reason = "Trend + Pullback + SMC confirmation"

    return {
        "Coin": pair,
        "Signal": final_signal,
        "Bias": bias,
        "Quality Score": f"{best_score}/100",
        "Reason": reason,
        "1H Trend": t1,
        "15M Trend": t15,
        "5M Trend": t5,
        "Entry Type": entry_type,
        "15M Structure": struct,
        "Liquidity Sweep": sweep,
        "5M FVG": gap,
        "5M Order Block": ob,
        **levels
    }


# APP SCREEN

st.info("हा Scanner फक्त सिग्नल देतो. स्वतः ट्रेड उघडत नाही.")

if st.button("LOAD FUTURES COINS"):
    try:
        with st.spinner("Loading CoinDCX market data..."):
            market = load_market()
            st.session_state["market"] = market

        st.success(f"{len(market)} active USDT Futures coins loaded.")

    except Exception as e:
        st.error(f"Market loading error: {e}")


if "market" in st.session_state:
    market = st.session_state["market"]

    st.subheader("Coin Selection")

    mode = st.radio(
        "Scan mode",
        ["TOP 10 COINS", "SELECT 2 COINS"],
        horizontal=True
    )

    if mode == "TOP 10 COINS":
        selected = market.head(10)["Coin"].tolist()

        st.dataframe(
            market.head(10),
            use_container_width=True,
            hide_index=True
        )

    else:
        selected = st.multiselect(
            "Choose any 2 Futures Coins",
            market["Coin"].tolist(),
            max_selections=2
        )

    st.caption("Minimum Quality Score: 70 / 100")

    if st.button("START SCAN", type="primary"):
        if not selected:
            st.warning("Please select coins.")

        else:
            results = []
            progress = st.progress(0)
            status = st.empty()

            for i, coin in enumerate(selected):
                status.write(f"Scanning {coin}...")

                try:
                    result = scan_coin(coin)

                    if result:
                        results.append(result)

                except Exception as e:
                    st.warning(f"{coin}: {e}")

                progress.progress((i + 1) / len(selected))

            status.success("Scan completed.")

            if results:
                result_df = pd.DataFrame(results)

                st.subheader("Scan Results")
                st.dataframe(
                    result_df,
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "DOWNLOAD RESULTS CSV",
                    result_df.to_csv(index=False),
                    file_name="trade_scanner_results.csv",
                    mime="text/csv"
                )

                a, b, c = st.columns(3)

                a.metric("LONG", int((result_df["Signal"] == "LONG").sum()))
                b.metric("SHORT", int((result_df["Signal"] == "SHORT").sum()))
                c.metric("WAIT", int((result_df["Signal"] == "WAIT").sum()))

            else:
                st.warning("No complete candle data found. Please scan again.")


st.divider()

st.caption(
    "Risk:Reward targets are theoretical and exclude fees/slippage. "
    "Quality Score is not win probability. SMC rules are simplified approximations. "
    "Backtest and paper trade before live trading."
)
