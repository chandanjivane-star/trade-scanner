
import streamlit as st
import requests
import pandas as pd
import time

st.set_page_config(
    page_title="TRADE SCANNER SMC",
    page_icon="📊",
    layout="wide"
)

API = "https://public.coindcx.com/market_data/candlesticks"
ACTIVE_API = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

st.title("📊 TRADE SCANNER PRO")
st.caption("CoinDCX Futures | EMA + SMC + Multi-Timeframe")

if "symbols" not in st.session_state:
    st.session_state.symbols = []


# -----------------------------
# LOAD FUTURES COINS
# -----------------------------
def load_symbols():
    response = requests.get(ACTIVE_API, timeout=25)
    response.raise_for_status()
    data = response.json()

    symbols = []

    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                symbol = item
            elif isinstance(item, dict):
                symbol = (
                    item.get("pair")
                    or item.get("symbol")
                    or item.get("instrument")
                )
            else:
                symbol = None

            if symbol and "USDT" in str(symbol).upper():
                symbols.append(str(symbol))

    return sorted(set(symbols))


# -----------------------------
# CANDLE DATA
# -----------------------------
def get_candles(pair, resolution, limit):
    now = int(time.time())
    seconds = int(resolution) * 60
    start = now - seconds * (limit + 5)

    params = {
        "pair": pair,
        "from": start,
        "to": now,
        "resolution": resolution,
        "pcode": "f"
    }

    response = requests.get(API, params=params, timeout=25)
    response.raise_for_status()

    data = response.json()

    if isinstance(data, dict):
        data = data.get("data", [])

    if not isinstance(data, list):
        return pd.DataFrame()

    df = pd.DataFrame(data)

    required = ["time", "open", "high", "low", "close"]

    if not all(col in df.columns for col in required):
        return pd.DataFrame()

    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=required)

    if df.empty:
        return df

    if df["time"].max() > 100000000000:
        df["time"] = df["time"] / 1000

    df = df.sort_values("time")
    df = df.drop_duplicates(subset=["time"])

    # Completed candles only
    df = df[df["time"] + seconds <= now]

    return df.tail(limit).reset_index(drop=True)


# -----------------------------
# EMA
# -----------------------------
def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def get_trend(df):
    if df.empty or len(df) < 25:
        return "DATA LOW"

    e9 = ema(df["close"], 9).iloc[-1]
    e21 = ema(df["close"], 21).iloc[-1]

    if e9 > e21:
        return "BULLISH"
    if e9 < e21:
        return "BEARISH"

    return "SIDEWAYS"


# -----------------------------
# 15M CANDLES
# -----------------------------
def make_15m_candles(df):
    if df.empty:
        return pd.DataFrame()

    data = df.copy()
    data["bucket"] = (data["time"] // 900) * 900

    rows = []

    for bucket, group in data.groupby("bucket"):
        group = group.sort_values("time")

        expected = [
            int(bucket),
            int(bucket + 300),
            int(bucket + 600)
        ]

        actual = group["time"].astype(int).tolist()

        if actual != expected:
            continue

        rows.append({
            "time": bucket,
            "open": group.iloc[0]["open"],
            "high": group["high"].max(),
            "low": group["low"].min(),
            "close": group.iloc[-1]["close"]
        })

    return pd.DataFrame(rows)


# -----------------------------
# ATR
# -----------------------------
def get_atr(df, period=14):
    if len(df) < period + 1:
        return None

    previous_close = df["close"].shift(1)

    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - previous_close).abs()
    tr3 = (df["low"] - previous_close).abs()

    true_range = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    value = true_range.tail(period).mean()

    if pd.isna(value):
        return None

    return float(value)


# -----------------------------
# CONFIRMED SWING POINTS
# -----------------------------
def get_swings(df, left=2, right=2):
    highs = []
    lows = []

    if len(df) < left + right + 5:
        return highs, lows

    for i in range(left, len(df) - right):
        high_window = df["high"].iloc[i-left:i+right+1]
        low_window = df["low"].iloc[i-left:i+right+1]

        if df["high"].iloc[i] == high_window.max():
            highs.append((i, float(df["high"].iloc[i])))

        if df["low"].iloc[i] == low_window.min():
            lows.append((i, float(df["low"].iloc[i])))

    return highs, lows


# -----------------------------
# BOS / CHOCH
# -----------------------------
def get_structure(df):
    result = {
        "Structure": "NO BREAK",
        "Swing High": None,
        "Swing Low": None
    }

    if len(df) < 20:
        return result

    highs, lows = get_swings(df)

    if not highs or not lows:
        return result

    # Last confirmed swings before the latest candle
    last_high = next(
        (p for p in reversed(highs) if p[0] < len(df) - 1),
        None
    )

    last_low = next(
        (p for p in reversed(lows) if p[0] < len(df) - 1),
        None
    )

    if last_high is None or last_low is None:
        return result

    latest = df.iloc[-1]
    previous = df.iloc[-2]

    result["Swing High"] = last_high[1]
    result["Swing Low"] = last_low[1]

    # Recent previous trend
    previous_trend = get_trend(df.iloc[:-1].tail(25))

    if latest["close"] > last_high[1] and previous["close"] <= last_high[1]:
        if previous_trend == "BEARISH":
            result["Structure"] = "BULLISH CHOCH"
        else:
            result["Structure"] = "BULLISH BOS"

    elif latest["close"] < last_low[1] and previous["close"] >= last_low[1]:
        if previous_trend == "BULLISH":
            result["Structure"] = "BEARISH CHOCH"
        else:
            result["Structure"] = "BEARISH BOS"

    return result


# -----------------------------
# LIQUIDITY SWEEP
# -----------------------------
def get_liquidity_sweep(df):
    if len(df) < 12:
        return "NONE"

    latest = df.iloc[-1]
    previous = df.iloc[-11:-1]

    old_low = float(previous["low"].min())
    old_high = float(previous["high"].max())

    # Price takes low liquidity and closes back above
    if latest["low"] < old_low and latest["close"] > old_low:
        return "BULLISH SWEEP"

    # Price takes high liquidity and closes back below
    if latest["high"] > old_high and latest["close"] < old_high:
        return "BEARISH SWEEP"

    return "NONE"


# -----------------------------
# 5M FAIR VALUE GAP
# -----------------------------
def get_fvg(df):
    if len(df) < 3:
        return "NONE"

    latest = df.iloc[-1]
    first = df.iloc[-3]

    if latest["low"] > first["high"]:
        return "BULLISH FVG"

    if latest["high"] < first["low"]:
        return "BEARISH FVG"

    return "NONE"


# -----------------------------
# 5M ORDER BLOCK
# -----------------------------
def get_order_block(df):
    if len(df) < 12:
        return "NONE"

    recent = df.iloc[-12:-1]

    for i in range(len(recent) - 1, -1, -1):
        candle = recent.iloc[i]

        future = recent.iloc[i+1:]

        if future.empty:
            continue

        if candle["close"] < candle["open"]:
            move = float(future["close"].iloc[-1] - candle["high"])

            if move > 0:
                return "BULLISH OB"

        if candle["close"] > candle["open"]:
            move = float(candle["low"] - future["close"].iloc[-1])

            if move > 0:
                return "BEARISH OB"

    return "NONE"


# -----------------------------
# 5M EMA PULLBACK
# -----------------------------
def get_entry(df):
    if len(df) < 30:
        return "WAIT", "DATA LOW"

    data = df.copy()

    data["ema9"] = ema(data["close"], 9)
    data["ema21"] = ema(data["close"], 21)

    latest = data.iloc[-1]
    previous = data.iloc[-2]
    recent = data.iloc[-6:-1]

    bullish = latest["ema9"] > latest["ema21"]
    bearish = latest["ema9"] < latest["ema21"]

    bullish_touch = (
        recent["low"] <= recent["ema9"]
    ).any()

    bearish_touch = (
        recent["high"] >= recent["ema9"]
    ).any()

    if (
        bullish
        and bullish_touch
        and latest["close"] > latest["ema9"]
        and latest["close"] > latest["open"]
    ):
        return "LONG", "PULLBACK"

    if (
        bearish
        and bearish_touch
        and latest["close"] < latest["ema9"]
        and latest["close"] < latest["open"]
    ):
        return "SHORT", "PULLBACK"

    return "WAIT", "NO ENTRY"


# -----------------------------
# QUALITY SCORE
# -----------------------------
def calculate_score(
    signal,
    trend1h,
    trend15,
    trend5,
    structure,
    sweep,
    fvg,
    order_block,
    entry_type
):
    score = 0

    if signal == "WAIT":
        return 0

    direction = signal

    if trend1h == ("BULLISH" if direction == "LONG" else "BEARISH"):
        score += 20

    if trend15 == ("BULLISH" if direction == "LONG" else "BEARISH"):
        score += 20

    if trend5 == ("BULLISH" if direction == "LONG" else "BEARISH"):
        score += 10

    if direction == "LONG":
        if structure in ["BULLISH BOS", "BULLISH CHOCH"]:
            score += 15
        if sweep == "BULLISH SWEEP":
            score += 15
        if fvg == "BULLISH FVG":
            score += 5
        if order_block == "BULLISH OB":
            score += 5

    else:
        if structure in ["BEARISH BOS", "BEARISH CHOCH"]:
            score += 15
        if sweep == "BEARISH SWEEP":
            score += 15
        if fvg == "BEARISH FVG":
            score += 5
        if order_block == "BEARISH OB":
            score += 5

    if entry_type == "PULLBACK":
        score += 10

    return min(score, 100)


# -----------------------------
# ENTRY / SL / TARGETS
# -----------------------------
def calculate_levels(df, signal):
    atr = get_atr(df)

    if atr is None or atr <= 0:
        return None

    entry = float(df.iloc[-1]["close"])
    recent = df.tail(10)

    if signal == "LONG":
        swing = float(recent["low"].min())
        stop = min(swing, entry - (1.5 * atr))

        risk = entry - stop

        if risk <= 0:
            return None

        target1 = entry + (2 * risk)
        target2 = entry + (3 * risk)
        target3 = entry + (4 * risk)

    else:
        swing = float(recent["high"].max())
        stop = max(swing, entry + (1.5 * atr))

        risk = stop - entry

        if risk <= 0:
            return None

        target1 = entry - (2 * risk)
        target2 = entry - (3 * risk)
        target3 = entry - (4 * risk)

    return {
        "Entry Price": entry,
        "Stop Loss": stop,
        "Target 1 (1:2)": target1,
        "Target 2 (1:3)": target2,
        "Target 3 (1:4)": target3,
        "ATR 14": atr
    }


# -----------------------------
# LOAD COINS
# -----------------------------
st.subheader("1. Load Futures Coins")

if st.button("LOAD FUTURES COINS", type="primary"):
    try:
        with st.spinner("Loading futures coins..."):
            st.session_state.symbols = load_symbols()

        st.success(
            f"{len(st.session_state.symbols)} Futures Coins Loaded"
        )

    except Exception as e:
        st.error(f"Coin loading error: {e}")


# -----------------------------
# SELECT COINS
# -----------------------------
st.subheader("2. Select Coins")

if st.session_state.symbols:

    selected = st.multiselect(
        "Select maximum 10 USDT Futures",
        options=st.session_state.symbols,
        default=[
            x for x in ["B-BTC_USDT"]
            if x in st.session_state.symbols
        ],
        max_selections=10
    )

    st.write(f"Selected Coins: {len(selected)} / 10")

    # -----------------------------
    # START SCAN
    # -----------------------------
    if st.button("START SCAN", type="primary"):

        if not selected:
            st.warning("Please select at least one coin.")

        else:
            results = []
            progress = st.progress(0)
            status = st.empty()

            for index, pair in enumerate(selected):
                status.write(f"Scanning {pair}...")

                try:
                    df5 = get_candles(pair, "5", 288)
                    df1h = get_candles(pair, "60", 72)
                    df15 = make_15m_candles(df5)

                    if (
                        len(df5) < 30
                        or len(df15) < 25
                        or len(df1h) < 25
                    ):
                        results.append({
                            "Coin": pair,
                            "Signal": "WAIT",
                            "Reason": "DATA LOW"
                        })

                        progress.progress((index + 1) / len(selected))
                        continue

                    trend1h = get_trend(df1h)
                    trend15 = get_trend(df15)
                    trend5 = get_trend(df5)

                    structure_data = get_structure(df15)
                    structure = structure_data["Structure"]

                    sweep = get_liquidity_sweep(df15)
                    fvg = get_fvg(df5)
                    order_block = get_order_block(df5)

                    entry_signal, entry_type = get_entry(df5)

                    signal = "WAIT"

                    if (
                        trend1h == "BULLISH"
                        and trend15 == "BULLISH"
                        and trend5 == "BULLISH"
                        and entry_signal == "LONG"
                    ):
                        signal = "LONG"

                    elif (
                        trend1h == "BEARISH"
                        and trend15 == "BEARISH"
                        and trend5 == "BEARISH"
                        and entry_signal == "SHORT"
                    ):
                        signal = "SHORT"

                    score = calculate_score(
                        signal,
                        trend1h,
                        trend15,
                        trend5,
                        structure,
                        sweep,
                        fvg,
                        order_block,
                        entry_type
                    )

                    row = {
                        "Coin": pair,
                        "Signal": signal,
                        "Quality Score": score,
                        "1H Trend": trend1h,
                        "15M Confirm": trend15,
                        "5M Trend": trend5,
                        "5M Entry": entry_signal,
                        "Entry Type": entry_type,
                        "15M Structure": structure,
                        "Liquidity Sweep": sweep,
                        "5M FVG": fvg,
                        "5M Order Block": order_block
                    }

                    if signal in ["LONG", "SHORT"]:
                        levels = calculate_levels(df5, signal)

                        if levels:
                            row.update(levels)
                        else:
                            row["Signal"] = "WAIT"
                            row["Quality Score"] = 0
                            row["Entry Type"] = "LEVEL ERROR"

                    results.append(row)

                except Exception as e:
                    results.append({
                        "Coin": pair,
                        "Signal": "ERROR",
                        "Error": str(e)
                    })

                progress.progress((index + 1) / len(selected))

            status.success("Scan Completed!")

            result_df = pd.DataFrame(results)

            st.subheader("3. Scanner Results")

            st.dataframe(
                result_df,
                use_container_width=True,
                hide_index=True
            )

            st.download_button(
                "DOWNLOAD RESULTS CSV",
                data=result_df.to_csv(index=False),
                file_name="trade_scanner_smc_results.csv",
                mime="text/csv"
            )

else:
    st.info("First click LOAD FUTURES COINS to load the coin list.")

st.divider()

st.caption(
    "SMC indicators are rule-based approximations, not guaranteed institutional signals. "
    "Quality Score is not a win probability. Targets are risk multiples, not liquidity targets. "
    "Backtest and paper trade before considering live trading."
)
