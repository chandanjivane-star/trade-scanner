
import streamlit as st
import requests
import pandas as pd
import time

st.set_page_config(
    page_title="TRADE SCANNER",
    page_icon="📊",
    layout="wide"
)

API = "https://public.coindcx.com/market_data/candlesticks"
ACTIVE_API = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

st.title("📊 TRADE SCANNER")
st.caption("CoinDCX USDT Futures | Multi-Timeframe Scanner")

# -----------------------------
# SESSION STATE
# -----------------------------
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
# GET CANDLES
# -----------------------------
def get_candles(pair, resolution, limit):
    now = int(time.time())

    seconds = int(resolution) * 60
    start = now - (seconds * (limit + 5))

    params = {
        "pair": pair,
        "from": start,
        "to": now,
        "resolution": resolution,
        "pcode": "f"
    }

    response = requests.get(
        API,
        params=params,
        timeout=25
    )
    response.raise_for_status()

    data = response.json()

    if isinstance(data, dict):
        data = data.get("data", [])

    if not isinstance(data, list):
        return pd.DataFrame()

    df = pd.DataFrame(data)

    required = ["open", "high", "low", "close"]

    if not all(col in df.columns for col in required):
        return pd.DataFrame()

    if "time" not in df.columns:
        return pd.DataFrame()

    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["time"] = pd.to_numeric(df["time"], errors="coerce")

    df = df.dropna(subset=["time"] + required)

    if df.empty:
        return df

    # Convert milliseconds to seconds if needed
    if df["time"].max() > 100000000000:
        df["time"] = df["time"] / 1000

    df = df.sort_values("time")
    df = df.drop_duplicates(subset=["time"])

    # Keep completed candles only
    df = df[df["time"] + seconds <= now]

    return df.tail(limit).reset_index(drop=True)


# -----------------------------
# EMA
# -----------------------------
def ema(series, period):
    return series.ewm(
        span=period,
        adjust=False
    ).mean()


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
# 15 MINUTE CANDLES
# -----------------------------
def make_15m_candles(df):
    if df.empty:
        return pd.DataFrame()

    data = df.copy()

    data["bucket"] = (
        (data["time"] // 900) * 900
    )

    rows = []

    for bucket, group in data.groupby("bucket"):
        group = group.sort_values("time")

        expected = [
            bucket,
            bucket + 300,
            bucket + 600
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
# 5M ENTRY
# -----------------------------
def get_entry(df):
    if len(df) < 30:
        return "WAIT", "DATA LOW"

    data = df.copy()

    data["ema9"] = ema(data["close"], 9)
    data["ema21"] = ema(data["close"], 21)

    previous = data.iloc[-2]
    latest = data.iloc[-1]

    # Bullish crossover
    if (
        previous["ema9"] <= previous["ema21"]
        and latest["ema9"] > latest["ema21"]
    ):
        return "LONG", "CROSSOVER"

    # Bearish crossover
    if (
        previous["ema9"] >= previous["ema21"]
        and latest["ema9"] < latest["ema21"]
    ):
        return "SHORT", "CROSSOVER"

    # Bullish pullback
    if (
        previous["low"] <= previous["ema9"]
        and latest["close"] > latest["ema9"]
        and latest["close"] > latest["open"]
    ):
        return "LONG", "PULLBACK"

    # Bearish pullback
    if (
        previous["high"] >= previous["ema9"]
        and latest["close"] < latest["ema9"]
        and latest["close"] < latest["open"]
    ):
        return "SHORT", "PULLBACK"

    return "WAIT", "NO ENTRY"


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
# LOAD BUTTON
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
# COIN SELECTION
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

                status.write(
                    f"Scanning {pair}..."
                )

                try:
                    # 5 minute data
                    df5 = get_candles(pair, "5", 288)

                    # 1 hour data
                    df1h = get_candles(pair, "60", 72)

                    # 15 minute data from 5 minute candles
                    df15 = make_15m_candles(df5)

                    if (
                        len(df5) < 30
                        or len(df15) < 25
                        or len(df1h) < 25
                    ):
                        results.append({
                            "Coin": pair,
                            "Signal": "WAIT",
                            "1H Trend": "DATA LOW",
                            "15M Confirm": "DATA LOW",
                            "5M Trend": "DATA LOW",
                            "5M Entry": "WAIT",
                            "Entry Type": "DATA LOW"
                        })

                        progress.progress(
                            (index + 1) / len(selected)
                        )
                        continue

                    trend1h = get_trend(df1h)
                    trend15 = get_trend(df15)
                    trend5 = get_trend(df5)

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

                    row = {
                        "Coin": pair,
                        "Signal": signal,
                        "1H Trend": trend1h,
                        "15M Confirm": trend15,
                        "5M Trend": trend5,
                        "5M Entry": entry_signal,
                        "Entry Type": entry_type
                    }

                    if signal in ["LONG", "SHORT"]:
                        levels = calculate_levels(
                            df5,
                            signal
                        )

                        if levels:
                            row.update(levels)
                        else:
                            row["Signal"] = "WAIT"
                            row["Entry Type"] = "LEVEL ERROR"

                    results.append(row)

                except Exception as e:
                    results.append({
                        "Coin": pair,
                        "Signal": "ERROR",
                        "Error": str(e)
                    })

                progress.progress(
                    (index + 1) / len(selected)
                )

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
                file_name="trade_scanner_results.csv",
                mime="text/csv"
            )

else:
    st.info(
        "First click LOAD FUTURES COINS to load the coin list."
    )


st.divider()

st.caption(
    "Educational scanner only. Signals are not guaranteed. "
    "Targets 1, 2 and 3 are mathematical risk multiples, "
    "not confirmed liquidity zones. Test with paper trading first."
)
