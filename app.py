
import streamlit as st
import requests
import time

st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Futures Market")

if "coins" not in st.session_state:
    st.session_state.coins = []

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

if st.button("🔄 LOAD FUTURES COINS"):
    try:
        response = requests.get(URL, timeout=20)
        response.raise_for_status()
        st.session_state.coins = response.json()
        st.success(f"Total Active Futures: {len(st.session_state.coins)}")
    except Exception as e:
        st.error(str(e))

if st.session_state.coins:
    st.write("First 5 Futures Coins:", st.session_state.coins[:5])

st.subheader("BTC-USDT Futures Data")

if st.button("LOAD BTC DATA"):
    try:
        url = "https://public.coindcx.com/market_data/candlesticks"
        params = {
            "pair": "B-BTC_USDT",
            "from": int(time.time()) - 3600,
            "to": int(time.time()),
            "resolution": "5",
            "pcode": "f"
        }
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        result = response.json()

        if result.get("s") == "ok":
            st.success("BTC Data Loaded!")
            st.json(result.get("data", []))
        else:
            st.error(str(result))
    except Exception as e:
        st.error(str(e))

st.subheader("🔥 TEST FIRST 5 COINS")

if st.button("SCAN 5 COINS"):
    if not st.session_state.coins:
        st.warning("First LOAD FUTURES COINS")
    else:
        for coin in st.session_state.coins[:5]:
            st.write(f"Checking {coin}")

            try:
                url = "https://public.coindcx.com/market_data/candlesticks"
                params = {
                    "pair": coin,
                    "from": int(time.time()) - 3600,
                    "to": int(time.time()),
                    "resolution": "5",
                    "pcode": "f"
                }

                response = requests.get(url, params=params, timeout=20)
                response.raise_for_status()
                result = response.json()

                if result.get("s") == "ok":
                    st.success(f"{coin} DATA OK")
                    st.json(result.get("data", []))
                else:
                    st.warning(f"{coin}: {result}")

            except Exception as e:
                st.error(f"{coin}: {e}")

            time.sleep(0.2)
