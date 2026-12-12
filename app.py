
import streamlit as st
import requests
import time
import math
import pandas as pd

st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Futures - All Coins Scanner")

if "coins" not in st.session_state:
    st.session_state.coins = []

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"


def get_ema(values, period):
    multiplier = 2 / (period + 1)
    ema = values[0]
    result = []

    for value in values:
        ema = value * multiplier + ema * (1 - multiplier)
        result.append(ema)

    return result


def get_candles(pair):
    url = "https://public.coindcx.com/market_data/candlesticks"
    now = int(time.time())

    params = {
        "pair": pair,
        "from": now - (6 * 60 * 60),
        "to": now,
        "resolution": "5",
        "pcode": "f"
    }

    response = requests.get(url, params=params, timeout=8)
    response.raise_for_status()

    result = response.json()

    if result.get("s") != "ok":
        raise Exception(str(result))

    candles = result.get("data", [])
    candles = sorted(candles, key=lambda x: x["time"])

    if len(candles) > 1:
        candles = candles[:-1]

    return candles


if st.button("🔄 LOAD FUTURES COINS"):
    try:
        response = requests.get(URL, timeout=20)
        response.raise_for_status()

        st.session_state.coins = response.json()

        st.success(
            f"Total Active Futures: {len(st.session_state.coins)}"
        )

    except Exception as e:
        st.error(f"Loading Error: {e}")


if st.session_state.coins:

    total = len(st.session_state.coins)

    st.success(f"Loaded {total} Futures Coins")

    st.write("सर्व कॉइन्स स्कॅन करण्यासाठी खाली क्लिक करा.")

    if st.button("🚀 SCAN ALL 510 COINS"):

        results = []
        errors = []

        progress = st.progress(0)
        status = st.empty()

        for index, coin in enumerate(st.session_state.coins):

            status.write(
                f"Scanning {index + 1}/{total}: {coin}"
            )

            try:
                candles = get_candles(coin)

                if len(candles) < 30:
                    errors.append({
                        "Coin": coin,
                        "Error": "Not enough candles"
                    })
                else:
                    closes = [
                        float(candle["close"])
                        for candle in candles
                    ]

                    ema9 = get_ema(closes, 9)
                    ema21 = get_ema(closes, 21)

                    previous_fast = ema9[-2]
                    previous_slow = ema21[-2]

                    current_fast = ema9[-1]
                    current_slow = ema21[-1]

                    if (
                        previous_fast <= previous_slow
                        and current_fast > current_slow
                    ):
                        signal = "LONG"

                    elif (
                        previous_fast >= previous_slow
                        and current_fast < current_slow
                    ):
                        signal = "SHORT"

                    else:
                        signal = "WAIT"

                    results.append({
                        "Coin": coin,
                        "Signal": signal,
                        "Price": closes[-1],
                        "EMA 9": current_fast,
                        "EMA 21": current_slow,
                        "Candles": len(candles)
                    })

            except Exception as e:
                errors.append({
                    "Coin": coin,
                    "Error": str(e)
                })

            progress.progress((index + 1) / total)
            time.sleep(0.25)

        status.success("✅ ALL COINS SCAN COMPLETED!")

        if results:
            df = pd.DataFrame(results)

            long_count = sum(df["Signal"] == "LONG")
            short_count = sum(df["Signal"] == "SHORT")
            wait_count = sum(df["Signal"] == "WAIT")

            st.subheader("📊 FINAL SCAN RESULTS")

            col1, col2, col3, col4 = st.columns(4)

            col1.metric("LONG", long_count)
            col2.metric("SHORT", short_count)
            col3.metric("WAIT", wait_count)
            col4.metric("SCANNED", len(results))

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
            st.write(f"Errors: {len(errors)}")
            st.dataframe(
                pd.DataFrame(errors),
                use_container_width=True
            )

else:
    st.info("First click LOAD FUTURES COINS")
