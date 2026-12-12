import streamlit as st
import requests

st.title("TRADE SCANNER")

url = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"

try:
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    coins = response.json()

    st.success("CoinDCX Connected!")
    st.write("Total Active Futures:", len(coins))
    st.write(coins)

except Exception as e:
    st.error(f"Connection Error: {e}")
