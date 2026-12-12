import streamlit as st
import requests
import time
st.set_page_config(page_title="TRADE SCANNER", layout="wide")

st.title("🚀 TRADE SCANNER")
st.subheader("CoinDCX Futures Market")

URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

if st.button("🔄 LOAD FUTURES COINS"):
    try:
        response = requests.get(URL, timeout=20)
        response.raise_for_status()
        coins = response.json()

        st.success(f"Total Active Futures: {len(coins)}")
        st.write(coins)

    except Exception as e:
        st.error(str(e))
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
            st.success("BTC Futures Data Loaded!")
            st.json(result.get("data", []))
        else:
            st.error(str(result))

    except Exception as e:
        st.error(str(e))
st.subheader("TEST: 5 FUTURES COINS")
if st.button("TEST 5 COINS DATA"):
    for coin in coins[:5]:
        st.write("Checking:", coin)
