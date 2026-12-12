
import streamlit as st
import requests
import time
import pandas as pd

st.set_page_config(
    page_title="TRADE SCANNER",
    layout="wide"
)

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Multi-Timeframe Futures Scanner")

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"
CANDLE_URL = "https://public.coindcx.com/market_data/candlesticks"

if "coins" not in st.session_state:
    st.session_state.coins = []


# EMA CALCULATION
def get_ema(values, period):
    multiplier = 2 / (period + 1)
    ema = values[0]
    result = []

    for value in values:
        ema = value * multiplier + ema * (1 - multiplier)
        result.append(ema)

    return result


# TIMESTAMP TO SECONDS
def timestamp_seconds(value):
    timestamp = int(value)

    if timestamp > 100000000000:
        timestamp = timestamp // 1000

    return timestamp


# GET CANDLE DATA
def get_candles(pair, resolution="5", hours=24):
    now = int(time.time())

    params = {
        "pair": pair,
        "from": now - (hours * 3600),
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

    candles = result.get("data", [])

    return sorted(candles, key=lambda x: x["time"])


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

        # Only use complete 15M groups
        if len(group) != 3:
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


# GET EMA TREND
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


# FIND RECENT 5M EMA CROSSOVER
def get_recent_entry(candles):
    closes = [float(c["close"]) for c in candles]

    ema9 = get_ema(closes, 9)
    ema21 = get_ema(closes, 21)

    # Check latest 3 completed candles
    start = max(1, len(closes) - 3)

    for i in range(len(closes) - 1, start - 1, -1):

        if ema9[i - 1] <= ema21[i - 1] and ema9[i] > ema21[i]:
            return "LONG", ema9[-1], ema21[-1]

        if ema9[i - 1] >= ema21[i - 1] and ema9[i] < ema21[i]:
            return "SHORT", ema9[-1], ema21[-1]

    return "WAIT", ema9[-1], ema21[-1]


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


    # MULTI TIMEFRAME SCANNER
    st.header("3. MULTI-TIMEFRAME SCANNER")

    st.write(
        "1H Trend + 15M Confirmation + 5M Entry"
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
                    # Fetch 5M data
                    raw_5m = get_candles(
                        coin,
                        resolution="5",
                        hours=24
                    )

                    candles_5m = completed_candles(
                        raw_5m,
                        5
                    )

                    # Create 15M from completed 5M
                    candles_15m = make_15m_candles(
                        candles_5m
                    )

                    # Fetch 1H data
                    raw_1h = get_candles(
                        coin,
                        resolution="60",
                        hours=72
                    )

                    candles_1h = completed_candles(
                        raw_1h,
                        60
                    )

                    if len(candles_5m) < 30:
                        raise Exception("Not enough 5M candles")

                    if len(candles_15m) < 30:
                        raise Exception("Not enough 15M candles")

                    if len(candles_1h) < 30:
                        raise Exception("Not enough 1H candles")

                    # Calculate trends
                    trend_1h, price_1h, ema9_1h, ema21_1h = get_trend(
                        candles_1h
                    )

                    trend_15m, price_15m, ema9_15m, ema21_15m = get_trend(
                        candles_15m
                    )

                    # 5M entry
                    entry, ema9_5m, ema21_5m = get_recent_entry(
                        candles_5m
                    )

                    # FINAL SIGNAL
                    if (
                        trend_1h == "BULLISH"
                        and trend_15m == "BULLISH"
                        and entry == "LONG"
                    ):
                        signal = "LONG"

                    elif (
                        trend_1h == "BEARISH"
                        and trend_15m == "BEARISH"
                        and entry == "SHORT"
                    ):
                        signal = "SHORT"

                    else:
                        signal = "WAIT"

                    results.append({
                        "Coin": coin,
                        "Signal": signal,
                        "1H Trend": trend_1h,
                        "15M Confirm": trend_15m,
                        "5M Entry": entry,
                        "Price": round(price_1h, 8),
                        "5M EMA 9": round(ema9_5m, 8),
                        "5M EMA 21": round(ema21_5m, 8),
                        "15M Candles": len(candles_15m),
                        "1H Candles": len(candles_1h)
                    })

                except Exception as e:
                    errors.append({
                        "Coin": coin,
                        "Error": str(e)
                    })

                progress.progress(
                    (index + 1) / len(selected)
                )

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

                st.dataframe(
                    df,
                    use_container_width=True
                )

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


# TIMEFRAME DATA TEST
st.header("4. TIMEFRAME DATA TEST")

st.write(
    "BTC-USDT: 5M, 15M and 1H completed candles"
)

if st.button("🧪 TEST TIMEFRAME DATA"):

    try:
        with st.spinner("Loading timeframe data..."):

            raw_5m = get_candles(
                "B-BTC_USDT",
                resolution="5",
                hours=24
            )

            candles_5m = completed_candles(
                raw_5m,
                5
            )

            candles_15m = make_15m_candles(
                candles_5m
            )

            raw_1h = get_candles(
                "B-BTC_USDT",
                resolution="60",
                hours=72
            )

            candles_1h = completed_candles(
                raw_1h,
                60
            )

        st.success("Timeframe Data Test Completed")

        col1, col2, col3 = st.columns(3)

        col1.metric("5M Candles", len(candles_5m))
        col2.metric("15M Candles", len(candles_15m))
        col3.metric("1H Candles", len(candles_1h))

        st.write("5M Data:")
        st.json(candles_5m[-2:])

        st.write("15M Data:")
        st.json(candles_15m[-2:])

        st.write("1H Data:")
        st.json(candles_1h[-2:])

    except Exception as e:
        st.error(f"Timeframe Test Error: {e}")


if not st.session_state.coins:
    st.info("First click LOAD FUTURES COINS")
