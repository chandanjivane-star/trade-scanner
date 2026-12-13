
import streamlit as st
import requests
import time
import pandas as pd

st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Multi-Timeframe Futures Scanner")

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"
CANDLE_URL = "https://public.coindcx.com/market_data/candlesticks"

if "coins" not in st.session_state:
    st.session_state.coins = []


# EMA
def get_ema(values, period):
    multiplier = 2 / (period + 1)
    ema = values[0]
    result = []

    for value in values:
        ema = value * multiplier + ema * (1 - multiplier)
        result.append(ema)

    return result


# TIMESTAMP
def timestamp_seconds(value):
    timestamp = int(value)

    if timestamp > 100000000000:
        timestamp //= 1000

    return timestamp


# GET CANDLES
def get_candles(pair, resolution="5", hours=24):
    now = int(time.time())

    params = {
        "pair": pair,
        "from": now - hours * 3600,
        "to": now,
        "resolution": resolution,
        "pcode": "f"
    }

    response = requests.get(
        CANDLE_URL,
        params=params,
        timeout=25
    )

    response.raise_for_status()
    result = response.json()

    if result.get("s") != "ok":
        raise Exception(str(result))

    return sorted(
        result.get("data", []),
        key=lambda x: x["time"]
    )


# REMOVE INCOMPLETE CANDLES
def completed_candles(candles, minutes):
    now = int(time.time())
    duration = minutes * 60

    return [
        candle for candle in candles
        if timestamp_seconds(candle["time"]) + duration <= now
    ]


# CREATE COMPLETE 15M CANDLES FROM 5M
def make_15m_candles(candles):
    groups = {}

    for candle in candles:
        timestamp = timestamp_seconds(candle["time"])
        bucket = (timestamp // 900) * 900

        groups.setdefault(bucket, []).append(candle)

    result = []

    for bucket in sorted(groups):
        group = sorted(
            groups[bucket],
            key=lambda x: x["time"]
        )

        times = [
            timestamp_seconds(x["time"])
            for x in group
        ]

        expected = [bucket, bucket + 300, bucket + 600]

        if times != expected:
            continue

        result.append({
            "time": bucket,
            "open": float(group[0]["open"]),
            "high": max(float(x["high"]) for x in group),
            "low": min(float(x["low"]) for x in group),
            "close": float(group[-1]["close"]),
            "volume": sum(
                float(x.get("volume", 0))
                for x in group
            )
        })

    return result


# TREND
def get_trend(candles):
    closes = [float(c["close"]) for c in candles]

    ema9 = get_ema(closes, 9)
    ema21 = get_ema(closes, 21)

    if ema9[-1] > ema21[-1]:
        trend = "BULLISH"
    elif ema9[-1] < ema21[-1]:
        trend = "BEARISH"
    else:
        trend = "NEUTRAL"

    return trend, closes[-1], ema9[-1], ema21[-1]


# 5M ENTRY
def get_entry(candles):
    closes = [float(c["close"]) for c in candles]
    opens = [float(c["open"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]

    ema9 = get_ema(closes, 9)
    ema21 = get_ema(closes, 21)

    trend = (
        "BULLISH" if ema9[-1] > ema21[-1]
        else "BEARISH" if ema9[-1] < ema21[-1]
        else "NEUTRAL"
    )

    # Recent crossover
    start = max(1, len(closes) - 3)

    for i in range(len(closes) - 1, start - 1, -1):

        if ema9[i - 1] <= ema21[i - 1] and ema9[i] > ema21[i]:
            return "LONG", "EMA CROSSOVER", ema9[-1], ema21[-1]

        if ema9[i - 1] >= ema21[i - 1] and ema9[i] < ema21[i]:
            return "SHORT", "EMA CROSSOVER", ema9[-1], ema21[-1]

    # Pullback
    if trend == "BULLISH":
        if (
            lows[-2] <= ema9[-2]
            and closes[-1] > ema9[-1]
            and closes[-1] > opens[-1]
        ):
            return "LONG", "PULLBACK", ema9[-1], ema21[-1]

    elif trend == "BEARISH":
        if (
            highs[-2] >= ema9[-2]
            and closes[-1] < ema9[-1]
            and closes[-1] < opens[-1]
        ):
            return "SHORT", "PULLBACK", ema9[-1], ema21[-1]

    return "WAIT", "NO ENTRY", ema9[-1], ema21[-1]


# ATR CALCULATION
def get_atr(candles, period=14):
    true_ranges = []

    for i in range(1, len(candles)):
        high = float(candles[i]["high"])
        low = float(candles[i]["low"])
        previous_close = float(candles[i - 1]["close"])

        tr = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close)
        )

        true_ranges.append(tr)

    if len(true_ranges) < period:
        raise Exception("Not enough candles for ATR")

    return sum(true_ranges[-period:]) / period


# ENTRY, STOP LOSS AND TARGETS
def calculate_trade_levels(candles, signal):
    entry = float(candles[-1]["close"])
    atr = get_atr(candles, 14)

    recent = candles[-11:-1]

    if len(recent) < 5:
        raise Exception("Not enough candles for swing calculation")

    if signal == "LONG":
        swing_low = min(float(c["low"]) for c in recent)

        # SL below both swing low and ATR distance
        stop_loss = min(
            swing_low,
            entry - (1.5 * atr)
        )

        risk = entry - stop_loss

        if risk <= 0:
            raise Exception("Invalid LONG stop loss")

        target1 = entry + (2 * risk)
        target2 = entry + (3 * risk)
        target3 = entry + (4 * risk)

    elif signal == "SHORT":
        swing_high = max(float(c["high"]) for c in recent)

        # SL above both swing high and ATR distance
        stop_loss = max(
            swing_high,
            entry + (1.5 * atr)
        )

        risk = stop_loss - entry

        if risk <= 0:
            raise Exception("Invalid SHORT stop loss")

        target1 = entry - (2 * risk)
        target2 = entry - (3 * risk)
        target3 = entry - (4 * risk)

    else:
        return {}

    return {
        "Entry": entry,
        "Stop Loss": stop_loss,
        "Target 1 (1:2)": target1,
        "Target 2 (1:3)": target2,
        "Target 3 (1:4)": target3,
        "ATR 14": atr
    }


# LOAD FUTURES
st.header("1. LOAD FUTURES COINS")

if st.button("🔄 LOAD FUTURES COINS"):
    try:
        response = requests.get(URL, timeout=20)
        response.raise_for_status()

        st.session_state.coins = response.json()

        st.success(
            f"Loaded {len(st.session_state.coins)} Futures Coins"
        )

    except Exception as e:
        st.error(f"Loading Error: {e}")


# SELECT COINS
if st.session_state.coins:

    coins = st.session_state.coins

    st.header("2. SELECT COINS")
    st.write(f"Available Futures: {len(coins)}")

    gold = [
        c for c in coins
        if "XAU" in c.upper() or "PAXG" in c.upper()
    ]

    silver = [
        c for c in coins
        if "XAG" in c.upper()
    ]

    st.write("🟡 Gold:", gold if gold else "Not available")
    st.write("⚪ Silver:", silver if silver else "Not available")

    selected = st.multiselect(
        "Search and select maximum 10 coins",
        options=coins,
        max_selections=10,
        placeholder="Search coin name..."
    )

    st.write(f"Selected: {len(selected)} / 10")

    # SCANNER
    st.header("3. MULTI-TIMEFRAME SCANNER")

    st.write(
        "1H Trend + 15M Confirmation + 5M Trend + Pullback Entry"
    )

    if st.button("🚀 START MULTI-TIMEFRAME SCAN"):

        if not selected:
            st.warning("Please select coins first.")

        else:
            results = []
            errors = []

            progress = st.progress(0)
            status = st.empty()

            for index, coin in enumerate(selected):

                status.write(
                    f"Scanning {index + 1}/{len(selected)}: {coin}"
                )

                try:
                    # 5M DATA
                    raw_5m = get_candles(
                        coin,
                        resolution="5",
                        hours=24
                    )

                    candles_5m = completed_candles(raw_5m, 5)

                    # 15M DATA
                    candles_15m = make_15m_candles(candles_5m)

                    # 1H DATA
                    raw_1h = get_candles(
                        coin,
                        resolution="60",
                        hours=72
                    )

                    candles_1h = completed_candles(raw_1h, 60)

                    if len(candles_5m) < 30:
                        raise Exception("Not enough 5M candles")

                    if len(candles_15m) < 30:
                        raise Exception("Not enough 15M candles")

                    if len(candles_1h) < 30:
                        raise Exception("Not enough 1H candles")

                    # TRENDS
                    trend_1h, price_1h, ema9_1h, ema21_1h = get_trend(
                        candles_1h
                    )

                    trend_15m, price_15m, ema9_15m, ema21_15m = get_trend(
                        candles_15m
                    )

                    trend_5m, price_5m, ema9_5m, ema21_5m = get_trend(
                        candles_5m
                    )

                    # ENTRY
                    entry, entry_type, entry_ema9, entry_ema21 = get_entry(
                        candles_5m
                    )

                    # FINAL SIGNAL
                    if (
                        trend_1h == "BULLISH"
                        and trend_15m == "BULLISH"
                        and trend_5m == "BULLISH"
                        and entry == "LONG"
                    ):
                        signal = "LONG"

                    elif (
                        trend_1h == "BEARISH"
                        and trend_15m == "BEARISH"
                        and trend_5m == "BEARISH"
                        and entry == "SHORT"
                    ):
                        signal = "SHORT"

                    else:
                        signal = "WAIT"

                    # TRADE LEVELS
                    levels = calculate_trade_levels(
                        candles_5m,
                        signal
                    ) if signal in ["LONG", "SHORT"] else {}

                    results.append({
                        "Coin": coin,
                        "Signal": signal,
                        "1H Trend": trend_1h,
                        "15M Confirm": trend_15m,
                        "5M Trend": trend_5m,
                        "5M Entry": entry,
                        "Entry Type": entry_type,
                        "Entry Price": levels.get("Entry"),
                        "Stop Loss": levels.get("Stop Loss"),
                        "Target 1 (1:2)": levels.get("Target 1 (1:2)"),
                        "Target 2 (1:3)": levels.get("Target 2 (1:3)"),
                        "Target 3 (1:4)": levels.get("Target 3 (1:4)"),
                        "ATR 14": levels.get("ATR 14"),
                        "15M Candles": len(candles_15m),
                        "1H Candles": len(candles_1h)
                    })

                except Exception as e:
                    errors.append({
                        "Coin": coin,
                        "Error": str(e)
                    })

                progress.progress((index + 1) / len(selected))
                time.sleep(0.25)

            status.success("✅ SCAN COMPLETED")

            if results:
                df = pd.DataFrame(results)

                long_count = sum(df["Signal"] == "LONG")
                short_count = sum(df["Signal"] == "SHORT")
                wait_count = sum(df["Signal"] == "WAIT")

                st.subheader("📊 MULTI-TIMEFRAME RESULTS")

                c1, c2, c3 = st.columns(3)

                c1.metric("LONG", long_count)
                c2.metric("SHORT", short_count)
                c3.metric("WAIT", wait_count)

                st.dataframe(df, use_container_width=True)

                st.subheader("🟢 LONG SIGNALS")
                st.dataframe(
                    df[df["Signal"] == "LONG"],
                    use_container_width=True
                )

                st.subheader("🔴 SHORT SIGNALS")
                st.dataframe(
                    df[df["Signal"] == "SHORT"],
                    use_container_width=True
                )

            if errors:
                st.subheader("⚠️ SCAN ERRORS")
                st.dataframe(
                    pd.DataFrame(errors),
                    use_container_width=True
                )


# TIMEFRAME TEST
st.header("4. TIMEFRAME DATA TEST")

if st.button("🧪 TEST TIMEFRAME DATA"):

    try:
        with st.spinner("Loading timeframe data..."):

            raw_5m = get_candles(
                "B-BTC_USDT",
                resolution="5",
                hours=24
            )

            candles_5m = completed_candles(raw_5m, 5)
            candles_15m = make_15m_candles(candles_5m)

            raw_1h = get_candles(
                "B-BTC_USDT",
                resolution="60",
                hours=72
            )

            candles_1h = completed_candles(raw_1h, 60)

        st.success("Timeframe Data Test Completed")

        col1, col2, col3 = st.columns(3)

        col1.metric("5M Candles", len(candles_5m))
        col2.metric("15M Candles", len(candles_15m))
        col3.metric("1H Candles", len(candles_1h))

    except Exception as e:
        st.error(f"Timeframe Test Error: {e}")


if not st.session_state.coins:
    st.info("First click LOAD FUTURES COINS")
