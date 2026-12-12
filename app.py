
import streamlit as st
import requests
import time

st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Futures Market")

if "coins" not in st.session_state:
    st.session_state.coins = []

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

def get_ema(values, period):
    multiplier = 2 / (period + 1)
    ema = values[0]

    result = []
    for value in values:
        ema = (value * multiplier) + (ema * (1 - multiplier))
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

    response = requests.get(url, params=params, timeout=20)
    response.raise_for_status()

    result = response.json()

    if result.get("s") != "ok":
        raise Exception(str(result))

    candles = result.get("data", [])
    candles = sorted(candles, key=lambda x: x["time"])

    # Latest candle may still be forming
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
        st.error(str(e))

if st.session_state.coins:
    st.write("First 5 Futures Coins:")
    st.write(st.session_state.coins[:5])

st.subheader("₿ BTC-USDT Futures Data")

if st.button("LOAD BTC DATA"):
    try:
        candles = get_candles("B-BTC_USDT")
        st.success(f"BTC Candles: {len(candles)}")
        st.json(candles)

    except Exception as e:
        st.error(str(e))

st.subheader("🔥 EMA 9 / EMA 21 SCANNER")

if st.button("SCAN 5 COINS"):
    if not st.session_state.coins:
        st.warning("First LOAD FUTURES COINS")

    else:
        for coin in st.session_state.coins[:5]:

            st.write(f"### {coin}")

            try:
                candles = get_candles(coin)

                if len(candles) < 30:
                    st.warning(
                        f"Not enough candles: {len(candles)}"
                    )
                    continue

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

                st.write(f"Candles: {len(candles)}")
                st.write(f"Latest Close: {closes[-1]}")
                st.write(f"EMA 9: {current_fast:.8f}")
                st.write(f"EMA 21: {current_slow:.8f}")

                if signal == "LONG":
                    st.success("🟢 LONG")

                elif signal == "SHORT":
                    st.error("🔴 SHORT")

                else:
                    st.info("⏳ WAIT")

            except Exception as e:
                st.warning(f"{coin}: {e}")

            time.sleep(0.2)
