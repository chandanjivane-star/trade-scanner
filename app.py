
import streamlit as st
import requests
import time

st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("Select Your 10 Futures Coins")

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

if "coins" not in st.session_state:
    st.session_state.coins = []


def get_ema(values, period):
    multiplier = 2 / (period + 1)
    ema = values[0]
    result = []

    for value in values:
        ema = value * multiplier + ema * (1 - multiplier)
        result.append(ema)

    return result


def get_candles(pair):
    now = int(time.time())

    params = {
        "pair": pair,
        "from": now - 6 * 60 * 60,
        "to": now,
        "resolution": "5",
        "pcode": "f"
    }

    response = requests.get(
        "https://public.coindcx.com/market_data/candlesticks",
        params=params,
        timeout=15
    )
    response.raise_for_status()

    result = response.json()

    if result.get("s") != "ok":
        raise Exception(str(result))

    candles = sorted(
        result.get("data", []),
        key=lambda x: x["time"]
    )

    if len(candles) > 1:
        candles = candles[:-1]

    return candles


if st.button("🔄 LOAD FUTURES COINS"):
    try:
        response = requests.get(URL, timeout=20)
        response.raise_for_status()

        st.session_state.coins = response.json()

        st.success(
            f"Loaded {len(st.session_state.coins)} active coins"
        )

    except Exception as e:
        st.error(f"Loading Error: {e}")


if st.session_state.coins:

    coins = st.session_state.coins

    st.success(f"Available Futures: {len(coins)}")

    gold = [
        c for c in coins
        if any(x in c.upper() for x in ["XAU", "PAXG"])
    ]

    silver = [
        c for c in coins
        if "XAG" in c.upper()
    ]

    st.write("🟡 Gold Futures:", gold if gold else "Not in active USDT list")
    st.write("⚪ Silver Futures:", silver if silver else "Not in active USDT list")

    selected = st.multiselect(
        "🔍 SEARCH AND SELECT MAXIMUM 10 COINS",
        options=coins,
        max_selections=10,
        placeholder="Type coin name to search..."
    )

    st.write(f"Selected: {len(selected)} / 10")

    if st.button("🚀 SCAN SELECTED COINS"):

        if not selected:
            st.warning("Please select at least one coin.")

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
                    candles = get_candles(coin)

                    if len(candles) < 30:
                        raise Exception("Not enough candles")

                    closes = [
                        float(c["close"]) for c in candles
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
                        "EMA 21": round(ema21[-1], 8)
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
                st.subheader("📊 SCAN RESULTS")

                long_count = sum(
                    r["Signal"] == "LONG" for r in results
                )
                short_count = sum(
                    r["Signal"] == "SHORT" for r in results
                )
                wait_count = sum(
                    r["Signal"] == "WAIT" for r in results
                )

                c1, c2, c3 = st.columns(3)
                c1.metric("LONG", long_count)
                c2.metric("SHORT", short_count)
                c3.metric("WAIT", wait_count)

                st.dataframe(
                    results,
                    use_container_width=True
                )

            if errors:
                st.subheader("⚠️ SCAN ERRORS")
                st.dataframe(
                    errors,
                    use_container_width=True
                )

else:
    st.info("First click LOAD FUTURES COINS")
