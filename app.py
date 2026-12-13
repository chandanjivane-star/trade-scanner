
@st.cache_data(ttl=60)
def load_market():
    symbols = get_json(ACTIVE_URL)
    prices_data = get_json(PRICE_URL)

    st.write("DEBUG: Symbols type:", type(symbols).__name__)
    st.write("DEBUG: Prices type:", type(prices_data).__name__)

    if isinstance(symbols, list):
        st.write("DEBUG: Symbols sample:", symbols[:5])
    else:
        raise ValueError("Instrument list is not a list")

    if isinstance(prices_data, dict):
        st.write("DEBUG: Price keys:", list(prices_data.keys())[:10])
        prices = prices_data.get("prices", {})
    else:
        raise ValueError("Prices response is not a dictionary")

    st.write("DEBUG: Prices sample:", list(prices.keys())[:5])

    matched = [s for s in symbols if s in prices]
    st.write("DEBUG: Matching coins:", len(matched))

    rows = []

    for symbol in matched:
        item = prices[symbol]

        try:
            volume = float(item.get("v", 0))
            last_price = float(item.get("ls", 0))
            change = float(item.get("pc", 0))
        except (TypeError, ValueError, AttributeError):
            continue

        if volume > 0 and last_price > 0:
            rows.append({
                "Coin": symbol,
                "24H Volume": volume,
                "Last Price": last_price,
                "24H Change %": change
            })

    st.write("DEBUG: Valid coins:", len(rows))

    if not rows:
        raise ValueError("No valid volume/price records found")

    return pd.DataFrame(rows).sort_values(
        "24H Volume", ascending=False
    ).reset_index(drop=True)
