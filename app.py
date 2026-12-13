
import streamlit as st
import requests
import pandas as pd
import time

st.set_page_config(
    page_title="TRADE SCANNER",
    page_icon="📊",
    layout="wide"
)

st.title("📊 TRADE SCANNER")
st.caption("CoinDCX USDT Futures | Multi-Timeframe | SMC")

MIN_QUALITY_SCORE = 70

CANDLE_URL = "https://public.coindcx.com/market_data/candlesticks"
INSTRUMENT_URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"


# -------------------------------
# LOAD FUTURES COINS
# -------------------------------

@st.cache_data(ttl=60)
def load_symbols():
    response = requests.get(INSTRUMENT_URL, timeout=20)
    response.raise_for_status()
    data = response.json()

    symbols = []

    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                pair = item
            elif isinstance(item, dict):
                pair = item.get("pair") or item.get("symbol")
            else:
                continue

            if pair and "USDT" in pair:
                symbols.append(pair)

    return sorted(set(symbols))


# -------------------------------
# LOAD CANDLES
# -------------------------------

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

    response = requests.get(
        CANDLE_URL,
        params=params,
        timeout=20
    )

    response.raise_for_status()
    data = response.json()

    if isinstance(data, dict):
        data = data.get("data", [])

    if not isinstance(data, list) or not data:
        return pd.DataFrame()

    df = pd.DataFrame(data)

    required = ["open", "high", "low", "close"]

    if not all(col in df.columns for col in required):
        return pd.DataFrame()

    if "time" not in df.columns:
        if "timestamp" in df.columns:
            df["time"] = df["timestamp"]
        else:
            return pd.DataFrame()

    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["time"] = pd.to_numeric(df["time"], errors="coerce")

    df = df.dropna(subset=required + ["time"])

    if df.empty:
        return pd.DataFrame()

    # Convert timestamp to seconds for completed candle check
    if df["time"].max() > 1e11:
        df["time"] = df["time"] / 1000

    df = df[df["time"] + seconds <= now]

    df = df.sort_values("time").tail(limit).reset_index(drop=True)

    return df


# -------------------------------
# EMA
# -------------------------------

def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def get_trend(df):

    if len(df) < 25:
        return "INSUFFICIENT DATA"

    e9 = ema(df["close"], 9).iloc[-1]
    e21 = ema(df["close"], 21).iloc[-1]

    if e9 > e21:
        return "BULLISH"

    if e9 < e21:
        return "BEARISH"

    return "SIDEWAYS"


# -------------------------------
# CREATE 15 MIN CANDLES
# -------------------------------

def make_15m_candles(df):

    if df.empty:
        return pd.DataFrame()

    temp = df.copy()

    temp["datetime"] = pd.to_datetime(
        temp["time"],
        unit="s",
        utc=True
    )

    temp = temp.set_index("datetime")

    aggregation = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last"
    }

    if "volume" in temp.columns:
        aggregation["volume"] = "sum"

    result = temp.resample("15min").agg(aggregation)
    result = result.dropna(subset=["open", "high", "low", "close"])

    return result.reset_index()


# -------------------------------
# ATR
# -------------------------------

def get_atr(df, period=14):

    if len(df) < period + 1:
        return 0

    previous_close = df["close"].shift(1)

    tr1 = df["high"] - df["low"]
    tr2 = abs(df["high"] - previous_close)
    tr3 = abs(df["low"] - previous_close)

    true_range = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    return float(true_range.tail(period).mean())


# -------------------------------
# SWING HIGH / LOW
# -------------------------------

def get_swings(df, left=2, right=2):

    swing_highs = []
    swing_lows = []

    for i in range(left, len(df) - right):

        high = df["high"].iloc[i]
        low = df["low"].iloc[i]

        if high == df["high"].iloc[i-left:i+right+1].max():
            swing_highs.append((i, high))

        if low == df["low"].iloc[i-left:i+right+1].min():
            swing_lows.append((i, low))

    return swing_highs, swing_lows


# -------------------------------
# BOS / CHOCH
# -------------------------------

def get_structure(df):

    if len(df) < 15:
        return "NO BREAK"

    swing_highs, swing_lows = get_swings(df)

    if not swing_highs or not swing_lows:
        return "NO BREAK"

    last_close = df["close"].iloc[-1]

    last_swing_high = swing_highs[-1][1]
    last_swing_low = swing_lows[-1][1]

    previous_trend = get_trend(df.iloc[:-1])

    if last_close > last_swing_high:

        if previous_trend == "BEARISH":
            return "BULLISH CHOCH"

        return "BULLISH BOS"

    if last_close < last_swing_low:

        if previous_trend == "BULLISH":
            return "BEARISH CHOCH"

        return "BEARISH BOS"

    return "NO BREAK"


# -------------------------------
# LIQUIDITY SWEEP
# -------------------------------

def get_liquidity_sweep(df):

    if len(df) < 12:
        return "NONE"

    latest = df.iloc[-1]
    previous = df.iloc[-11:-1]

    previous_high = previous["high"].max()
    previous_low = previous["low"].min()

    if (
        latest["high"] > previous_high
        and latest["close"] < previous_high
    ):
        return "BEARISH SWEEP"

    if (
        latest["low"] < previous_low
        and latest["close"] > previous_low
    ):
        return "BULLISH SWEEP"

    return "NONE"


# -------------------------------
# FAIR VALUE GAP
# -------------------------------

def get_fvg(df):

    if len(df) < 3:
        return "NONE"

    first = df.iloc[-3]
    latest = df.iloc[-1]

    if latest["low"] > first["high"]:
        return "BULLISH FVG"

    if latest["high"] < first["low"]:
        return "BEARISH FVG"

    return "NONE"


# -------------------------------
# ORDER BLOCK
# -------------------------------

def get_order_block(df):

    if len(df) < 5:
        return "NONE"

    recent = df.iloc[-6:-1]
    latest = df.iloc[-1]

    for i in range(len(recent) - 1, -1, -1):

        candle = recent.iloc[i]

        if (
            candle["close"] < candle["open"]
            and latest["close"] > candle["high"]
        ):
            return "BULLISH OB"

        if (
            candle["close"] > candle["open"]
            and latest["close"] < candle["low"]
        ):
            return "BEARISH OB"

    return "NONE"


# -------------------------------
# 5M PULLBACK ENTRY
# -------------------------------

def get_entry(df):

    if len(df) < 30:
        return "WAIT", "NO ENTRY"

    temp = df.copy()

    temp["EMA9"] = ema(temp["close"], 9)
    temp["EMA21"] = ema(temp["close"], 21)

    latest = temp.iloc[-1]
    previous = temp.iloc[-6:-1]

    trend = get_trend(temp)

    if trend == "BULLISH":

        touched = (
            (previous["low"] <= previous["EMA9"])
            | (previous["close"] <= previous["EMA9"])
        ).any()

        if (
            touched
            and latest["close"] > latest["EMA9"]
            and latest["close"] > latest["open"]
        ):
            return "LONG", "PULLBACK"

    if trend == "BEARISH":

        touched = (
            (previous["high"] >= previous["EMA9"])
            | (previous["close"] >= previous["EMA9"])
        ).any()

        if (
            touched
            and latest["close"] < latest["EMA9"]
            and latest["close"] < latest["open"]
        ):
            return "SHORT", "PULLBACK"

    return "WAIT", "NO ENTRY"


# -------------------------------
# QUALITY SCORE
# -------------------------------

def calculate_score(
    direction,
    trend_1h,
    trend_15m,
    trend_5m,
    structure,
    sweep,
    fvg,
    order_block,
    entry_type
):

    if direction not in ["LONG", "SHORT"]:
        return 0

    score = 0

    matching_trend = (
        "BULLISH" if direction == "LONG" else "BEARISH"
    )

    matching_structure = (
        ["BULLISH BOS", "BULLISH CHOCH"]
        if direction == "LONG"
        else ["BEARISH BOS", "BEARISH CHOCH"]
    )

    matching_sweep = (
        "BULLISH SWEEP" if direction == "LONG"
        else "BEARISH SWEEP"
    )

    matching_fvg = (
        "BULLISH FVG" if direction == "LONG"
        else "BEARISH FVG"
    )

    matching_ob = (
        "BULLISH OB" if direction == "LONG"
        else "BEARISH OB"
    )

    # Trend alignment
    if trend_1h == matching_trend:
        score += 15

    if trend_15m == matching_trend:
        score += 15

    if trend_5m == matching_trend:
        score += 10

    # Important SMC confirmations
    if structure in matching_structure:
        score += 20

    if sweep == matching_sweep:
        score += 20

    # Other confirmations
    if fvg == matching_fvg:
        score += 5

    if order_block == matching_ob:
        score += 5

    if entry_type == "PULLBACK":
        score += 10

    return min(score, 100)


# -------------------------------
# ENTRY / SL / TARGETS
# -------------------------------

def calculate_levels(df, direction, atr):

    entry = float(df["close"].iloc[-1])

    recent = df.tail(10)

    if direction == "LONG":

        swing_low = float(recent["low"].min())
        atr_stop = entry - (1.5 * atr)

        stop_loss = min(swing_low, atr_stop)

        risk = entry - stop_loss

        if risk <= 0:
            return None

        target1 = entry + (2 * risk)
        target2 = entry + (3 * risk)
        target3 = entry + (4 * risk)

    else:

        swing_high = float(recent["high"].max())
        atr_stop = entry + (1.5 * atr)

        stop_loss = max(swing_high, atr_stop)

        risk = stop_loss - entry

        if risk <= 0:
            return None

        target1 = entry - (2 * risk)
        target2 = entry - (3 * risk)
        target3 = entry - (4 * risk)

    return {
        "Entry Price": entry,
        "Stop Loss": stop_loss,
        "Target 1": target1,
        "Target 2": target2,
        "Target 3": target3,
        "ATR": atr
    }


# -------------------------------
# SCAN ONE COIN
# -------------------------------

def scan_coin(pair):

    df_5m = get_candles(pair, 5, 288)
    df_1h = get_candles(pair, 60, 72)

    if len(df_5m) < 30 or len(df_1h) < 25:
        return None

    df_15m = make_15m_candles(df_5m)

    if len(df_15m) < 25:
        return None

    trend_1h = get_trend(df_1h)
    trend_15m = get_trend(df_15m)
    trend_5m = get_trend(df_5m)

    entry_signal, entry_type = get_entry(df_5m)

    structure = get_structure(df_15m)
    sweep = get_liquidity_sweep(df_15m)
    fvg = get_fvg(df_5m)
    order_block = get_order_block(df_5m)

    direction = "WAIT"

    if (
        trend_1h == "BULLISH"
        and trend_15m == "BULLISH"
        and trend_5m == "BULLISH"
        and entry_signal == "LONG"
    ):
        direction = "LONG"

    elif (
        trend_1h == "BEARISH"
        and trend_15m == "BEARISH"
        and trend_5m == "BEARISH"
        and entry_signal == "SHORT"
    ):
        direction = "SHORT"

    score = calculate_score(
        direction,
        trend_1h,
        trend_15m,
        trend_5m,
        structure,
        sweep,
        fvg,
        order_block,
        entry_type
    )

    # Minimum Quality Score filter
    final_signal = direction

    if score < MIN_QUALITY_SCORE:
        final_signal = "WAIT"

    levels = {
        "Entry Price": None,
        "Stop Loss": None,
        "Target 1": None,
        "Target 2": None,
        "Target 3": None,
        "ATR": None
    }

    if final_signal in ["LONG", "SHORT"]:

        atr = get_atr(df_5m)

        if atr > 0:
            calculated = calculate_levels(
                df_5m,
                final_signal,
                atr
            )

            if calculated:
                levels = calculated
            else:
                final_signal = "WAIT"

        else:
            final_signal = "WAIT"

    return {
        "Coin": pair,
        "Signal": final_signal,
        "Quality Score": score,
        "1H Trend": trend_1h,
        "15M Confirm": trend_15m,
        "5M Trend": trend_5m,
        "5M Entry": entry_signal,
        "Entry Type": entry_type,
        "15M Structure": structure,
        "Liquidity Sweep": sweep,
        "5M FVG": fvg,
        "5M Order Block": order_block,
        **levels
    }


# -------------------------------
# STREAMLIT APP
# -------------------------------

if "symbols" not in st.session_state:
    st.session_state.symbols = []

if st.button("LOAD FUTURES COINS"):

    try:
        with st.spinner("Loading Futures Coins..."):
            st.session_state.symbols = load_symbols()

        st.success(
            f"{len(st.session_state.symbols)} Futures Coins Loaded"
        )

    except Exception as e:
        st.error(f"Coin loading error: {e}")


if st.session_state.symbols:

    selected_coins = st.multiselect(
        "Select Futures Coins (Maximum 10)",
        st.session_state.symbols,
        default=st.session_state.symbols[:10],
        max_selections=10
    )

    if st.button("START SCAN"):

        results = []

        progress = st.progress(0)
        status = st.empty()

        total = len(selected_coins)

        if total == 0:
            st.warning("Please select coins first.")

        else:

            for index, coin in enumerate(selected_coins):

                status.write(f"Scanning: {coin}")

                try:
                    result = scan_coin(coin)

                    if result:
                        results.append(result)

                except Exception as e:
                    st.warning(f"{coin}: {e}")

                progress.progress((index + 1) / total)

            status.write("Scan Completed")

            if results:

                result_df = pd.DataFrame(results)

                st.subheader("Futures Scan Results")

                st.dataframe(
                    result_df,
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "DOWNLOAD CSV",
                    result_df.to_csv(index=False),
                    file_name="trade_scanner_results.csv",
                    mime="text/csv"
                )

                st.subheader("Signal Summary")

                long_count = (
                    result_df["Signal"] == "LONG"
                ).sum()

                short_count = (
                    result_df["Signal"] == "SHORT"
                ).sum()

                wait_count = (
                    result_df["Signal"] == "WAIT"
                ).sum()

                col1, col2, col3 = st.columns(3)

                col1.metric("LONG", int(long_count))
                col2.metric("SHORT", int(short_count))
                col3.metric("WAIT", int(wait_count))

            else:
                st.warning(
                    "No scan results. Please try again."
                )


st.divider()

st.caption(
    "Minimum Quality Score: 70 | "
    "Below 70 = WAIT | "
    "SMC rules are simplified approximations. "
    "Score is not a win probability. "
    "Backtest and paper trade before live trading."
)
