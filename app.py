
import streamlit as st
import requests
import time
import pandas as pd

st.set_page_config(
    page_title="TRADE SCANNER",
    layout="wide"
)

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Futures Scanner")

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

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
        "https://public.coindcx.com/market_data/candlesticks",
        params=params,
        timeout=20
    )

    response.raise_for_status()

    result = response.json()

    if result.get("s") != "ok":
        raise Exception(str(result))

    candles = result.get("data", [])

    return sorted(candles, key=lambda x: x["time"])


# CREATE 15M CANDLES FROM 5M CANDLES
def make_15m_candles(candles):
    groups = {}

    for candle in candles:
        timestamp = int(candle["time"])

        if timestamp > 100000000000:
            bucket = (timestamp // 900000) * 900000
        else:
            bucket = (timestamp // 900) * 900

        groups.setdefault(bucket, []).append(candle)

    result = []

    for bucket in sorted(groups):
        group = sorted(
            groups[bucket],
            key=lambda x: x["time"]
        )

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


    # SCAN SELECTED COINS
    st.header("3. SCAN SELECTED COINS")

    if st.button("🚀 SCAN SELECTED COINS"):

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
                    candles = get_candles(
                        coin,
                        resolution="5",
                        hours=6
                    )

                    # Remove latest incomplete candle
                    if len(candles) > 1:
                        candles = candles[:-1]

                    if len(candles) < 30:
                        raise Exception("Not enough candles")

                    closes = [
                        float(c["close"])
                        for c in candles
                    ]

                    ema9 = get_ema(closes, 9)
                    ema21 = get_ema(closes, 21)

                    if (
                        ema9[-2] <= ema21[-2]
                        and ema9[-1] > ema21[-1]
                    ):
                        signal = "LONG"

                    elif (
                        ema9[-2] >= ema21[-2]
                        and ema9[-1] < ema21[-1]
                    ):
                        signal = "SHORT"

                    else:
                        signal = "WAIT"

                    results.append({
                        "Coin": coin,
                        "Signal": signal,
                        "Price": closes[-1],
                        "EMA 9": round(ema9[-1], 8),
                        "EMA 21": round(ema21[-1], 8),
                        "Candles": len(candles)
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

                long_count = sum(
                    df["Signal"] == "LONG"
                )

                short_count = sum(
                    df["Signal"] == "SHORT"
                )

                wait_count = sum(
                    df["Signal"] == "WAIT"
                )

                st.subheader("📊 SCAN RESULTS")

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


# TIMEFRAME TEST
st.header("4. TIMEFRAME DATA TEST")

st.write(
    "BTC-USDT वर 5M, 15M आणि 1H Candle Data तपासा."
)

if st.button("🧪 TEST TIMEFRAME DATA"):

    try:
        with st.spinner("Loading timeframe data..."):

            candles_5m = get_candles(
                "B-BTC_USDT",
                resolution="5",
                hours=24
            )

            candles_1h = get_candles(
                "B-BTC_USDT",
                resolution="60",
                hours=72
            )

            candles_15m = make_15m_candles(
                candles_5m
            )

        st.success("Timeframe Data Test Completed")

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "5M Candles",
            len(candles_5m)
        )

        col2.metric(
            "15M Candles",
            len(candles_15m)
        )

        col3.metric(
            "1H Candles",
            len(candles_1h)
        )

        st.write("5M Data:")
        st.json(candles_5m[-2:])

        st.write("15M Data (created from 5M):")
        st.json(candles_15m[-2:])

        st.write("1H Data:")
        st.json(candles_1h[-2:])

    except Exception as e:
        st.error(f"Timeframe Test Error: {e}")


if not st.session_state.coins:
    st.info("First click LOAD FUTURES COINS")
