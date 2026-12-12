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
st.subheader("BTC-USDT Market Data")
st.write("BTC data test coming next...")
