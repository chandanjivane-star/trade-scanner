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
            "interval": "5m",
            "limit": 10
        }

        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        data = response.json()

        st.success("BTC Data Loaded!")
        st.write(data)

    except Exception as e:
        st.error(str(e))
