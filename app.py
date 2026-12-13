
import streamlit as st
import requests
import pandas as pd
import time

st.set_page_config(
    page_title="TRADE SCANNER",
    page_icon="📊",
    layout="wide"
)

st.title("📊 CHANDAN FUTURES SCANNER")

MIN_SCORE = 70

ACTIVE_URL = (
    "https://api.coindcx.com/exchange/v1/derivatives/"
    "futures/data/active_instruments"
)

PRICE_URL = (
    "https://public.coindcx.com/market_data/v3/"
    "current_prices/futures/rt"
)

CANDLE_URL = (
    "https://public.coindcx.com/market_data/candlesticks"
)


# -----------------------------
# COMMON HELPERS
# -----------------------------

def get_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        timeout=20
    )
    response.raise_for_status()
    return response.json()


def extract_list(data):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ["data", "result", "instruments", "prices"]:
            if isinstance(data.get(key), list):
                return data[key]

    return []


def get_price_records():
    data = get_json(PRICE_URL)
    records = []

    if isinstance(data, dict):
        for key in ["data", "result", "prices"]:
            if isinstance(data.get(key), list):
                data = data[key]
                break

        else:
            for pair, value in data.items():
                if isinstance(value, dict):
                    item = value.copy()
                    item.setdefault("pair", pair)
                    records.append(item)

            return records

    if isinstance(data, list):
        return data

    return records


def first_value(row, keys, default=0):
    for key in keys:
        if key in row and row[key] is not None:
            try:
                return float(row[key])
            except (ValueError, TypeError):
                pass

    return default


# -----------------------------
# LOAD FUTURES MARKET
# -----------------------------

def load_market():

    params = {
        "margin_currency_short_name[]": "USDT"
    }

    instrument_data = get_json(
        ACTIVE_URL,
        params=params
    )

    instruments = extract_list(instrument_data)

    pairs = []

    for item in instruments:
        if isinstance(item, str):
            pair = item

        elif isinstance(item, dict):
            pair = (
                item.get("pair")
                or item.get("symbol")
                or item.get("instrument_name")
            )

        else:
            pair = None

        if pair and "USDT" in str(pair):
            pairs.append(str(pair))

    pairs = list(dict.fromkeys(pairs))

    price_records = get_price_records()
    price_map = {}

    for item in price_records:
        if not isinstance(item, dict):
            continue

        pair = (
            item.get("pair")
            or item.get("symbol")
            or item.get("instrument_name")
        )

        if not pair:
            continue

        price_map[str(pair)] = item

    rows = []

    for pair in pairs:
        item = price_map.get(pair, {})

        volume = first_value(
            item,
            [
                "v",
                "volume",
                "volume_24h",
                "quote_volume",
                "turnover"
            ]
        )

        price = first_value(
            item,
            [
                "p",
                "price",
                "last_price",
                "mark_price"
            ]
        )

        rows.append({
            "Coin": pair,
            "Price": price,
            "24H Volume": volume
        })

    market = pd.DataFrame(rows)

    if market.empty:
        raise Exception(
            "CoinDCX market data unavailable. Please try again."
        )

    market = market.sort_values(
        "24H Volume",
        ascending=False
    )

    return market.reset_index(drop=True)


# -----------------------------
# CANDLE DATA
# -----------------------------

def get_candles(pair, interval, limit):

    params = {
        "pair": pair,
        "interval": f"{interval}m",
        "limit": limit,
        "pcode": "f"
    }

    data = get_json(
        CANDLE_URL,
        params=params
    )

    records = extract_list(data)

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)

    required = ["open", "high", "low", "close"]

    for column in required:
        if column not in df.columns:
            return pd.DataFrame()

    for column in required:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = df.dropna(
        subset=required
    )

    if "time" in df.columns:
        df = df.sort_values("time")

    elif "timestamp" in df.columns:
        df = df.sort_values("timestamp")

    return df.reset_index(drop=True)


def make_15m(df):

    if len(df) < 45:
        return pd.DataFrame()

    temp = df.copy()

    if "time" in temp.columns:
        temp["datetime"] = pd.to_datetime(
            temp["time"],
            unit="ms",
            errors="coerce"
        )

    elif "timestamp" in temp.columns:
        temp["datetime"] = pd.to_datetime(
            temp["timestamp"],
            unit="ms",
            errors="coerce"
        )

    else:
        return pd.DataFrame()

    temp = temp.dropna(
        subset=["datetime"]
    )

    temp = temp.set_index("datetime")

    result = temp.resample("15min").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last"
    })

    result = result.dropna().reset_index()

    return result


# -----------------------------
# INDICATORS
# -----------------------------

def ema(series, period):
    return series.ewm(
        span=period,
        adjust=False
    ).mean()


def trend(df):

    if len(df) < 25:
        return "NEUTRAL"

    close = df["close"]

    ema9 = ema(close, 9)
    ema21 = ema(close, 21)

    if ema9.iloc[-2] > ema21.iloc[-2]:
        return "BULLISH"

    if ema9.iloc[-2] < ema21.iloc[-2]:
        return "BEARISH"

    return "NEUTRAL"


def atr_value(df, period=14):

    if len(df) < period + 2:
        return 0

    high = df["high"]
    low = df["low"]
    close = df["close"]

    previous_close = close.shift(1)

    tr = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    value = tr.rolling(period).mean().iloc[-2]

    if pd.isna(value):
        return 0

    return float(value)


# -----------------------------
# MARKET STRUCTURE
# -----------------------------

def structure(df):

    if len(df) < 12:
        return "NO BREAK"

    last = df.iloc[-2]
    previous = df.iloc[-12:-2]

    previous_high = previous["high"].max()
    previous_low = previous["low"].min()

    if last["close"] > previous_high:
        return "BULLISH BOS"

    if last["close"] < previous_low:
        return "BEARISH BOS"

    return "NO BREAK"


# -----------------------------
# LIQUIDITY SWEEP
# -----------------------------

def liquidity_sweep(df):

    if len(df) < 12:
        return "NONE"

    # Last completed candle
    last = df.iloc[-2]

    # Previous 10 completed candles
    previous = df.iloc[-12:-2]

    previous_high = float(
        previous["high"].max()
    )

    previous_low = float(
        previous["low"].min()
    )

    last_high = float(last["high"])
    last_low = float(last["low"])
    last_close = float(last["close"])

    # Bearish sweep:
    # Price takes previous high and closes below it
    if (
        last_high > previous_high
        and last_close < previous_high
    ):
        return "BEARISH SWEEP"

    # Bullish sweep:
    # Price takes previous low and closes above it
    if (
        last_low < previous_low
        and last_close > previous_low
    ):
        return "BULLISH SWEEP"

    return "NONE"


# -----------------------------
# FAIR VALUE GAP
# -----------------------------

def fvg(df):

    if len(df) < 4:
        return "NONE"

    first = df.iloc[-4]
    last = df.iloc[-2]

    if last["low"] > first["high"]:
        return "BULLISH FVG"

    if last["high"] < first["low"]:
        return "BEARISH FVG"

    return "NONE"


# -----------------------------
# ORDER BLOCK
# -----------------------------

def order_block(df):

    if len(df) < 7:
        return "NONE"

    recent = df.iloc[-7:-2]
    last = df.iloc[-2]

    for i in range(len(recent) - 1, -1, -1):

        candle = recent.iloc[i]

        if (
            candle["close"] < candle["open"]
            and last["close"] > candle["high"]
        ):
            return "BULLISH OB"

        if (
            candle["close"] > candle["open"]
            and last["close"] < candle["low"]
        ):
            return "BEARISH OB"

    return "NONE"


# -----------------------------
# PULLBACK ENTRY
# -----------------------------

def pullback_entry(df):

    if len(df) < 30:
        return "WAIT", "NO ENTRY"

    temp = df.copy()

    temp["ema9"] = ema(
        temp["close"],
        9
    )

    direction = trend(temp)

    last = temp.iloc[-2]
    previous = temp.iloc[-7:-2]

    if direction == "BULLISH":

        touched = (
            (previous["low"] <= previous["ema9"])
            |
            (previous["close"] <= previous["ema9"])
        ).any()

        if (
            touched
            and last["close"] > last["ema9"]
            and last["close"] > last["open"]
        ):
            return "LONG", "PULLBACK"

    if direction == "BEARISH":

        touched = (
            (previous["high"] >= previous["ema9"])
            |
            (previous["close"] >= previous["ema9"])
        ).any()

        if (
            touched
            and last["close"] < last["ema9"]
            and last["close"] < last["open"]
        ):
            return "SHORT", "PULLBACK"

    return "WAIT", "NO ENTRY"


# -----------------------------
# QUALITY SCORE
# -----------------------------

def quality_score(
    direction,
    t1,
    t15,
    t5,
    struct,
    sweep,
    gap,
    ob,
    entry
):

    wanted = (
        "BULLISH"
        if direction == "LONG"
        else "BEARISH"
    )

    wanted_struct = (
        ["BULLISH BOS", "BULLISH CHOCH"]
        if direction == "LONG"
        else ["BEARISH BOS", "BEARISH CHOCH"]
    )

    wanted_sweep = (
        "BULLISH SWEEP"
        if direction == "LONG"
        else "BEARISH SWEEP"
    )

    wanted_gap = (
        "BULLISH FVG"
        if direction == "LONG"
        else "BEARISH FVG"
    )

    wanted_ob = (
        "BULLISH OB"
        if direction == "LONG"
        else "BEARISH OB"
    )

    score = 0

    if t1 == wanted:
        score += 15

    if t15 == wanted:
        score += 15

    if t5 == wanted:
        score += 10

    if struct in wanted_struct:
        score += 20

    if sweep == wanted_sweep:
        score += 20

    if gap == wanted_gap:
        score += 5

    if ob == wanted_ob:
        score += 5

    if entry == direction:
        score += 10

    return score


# -----------------------------
# RISK LEVELS
# -----------------------------

def risk_levels(df, direction, atr):

    entry = float(
        df["close"].iloc[-2]
    )

    recent = df.iloc[-12:-2]

    if direction == "LONG":

        sl = min(
            float(recent["low"].min()),
            entry - 1.5 * atr
        )

        risk = entry - sl

        if risk <= 0:
            return None

        return {
            "Entry": entry,
            "Stop Loss": sl,
            "Target 1 (1:2)": entry + 2 * risk,
            "Target 2 (1:3)": entry + 3 * risk,
            "Target 3 (1:4)": entry + 4 * risk,
            "Risk per unit": risk
        }

    sl = max(
        float(recent["high"].max()),
        entry + 1.5 * atr
    )

    risk = sl - entry

    if risk <= 0:
        return None

    return {
        "Entry": entry,
        "Stop Loss": sl,
        "Target 1 (1:2)": entry - 2 * risk,
        "Target 2 (1:3)": entry - 3 * risk,
        "Target 3 (1:4)": entry - 4 * risk,
        "Risk per unit": risk
    }


# -----------------------------
# SCAN ONE COIN
# -----------------------------

def scan_coin(pair):

    df5 = get_candles(pair, 5, 288)
    df1h = get_candles(pair, 60, 72)

    if len(df5) < 30 or len(df1h) < 25:
        return None

    df15 = make_15m(df5)

    if len(df15) < 25:
        return None

    t1 = trend(df1h)
    t15 = trend(df15)
    t5 = trend(df5)

    entry, entry_type = pullback_entry(df5)

    struct = structure(df15)
    sweep = liquidity_sweep(df15)
    gap = fvg(df5)
    ob = order_block(df5)

    long_score = quality_score(
        "LONG",
        t1, t15, t5,
        struct, sweep, gap, ob, entry
    )

    short_score = quality_score(
        "SHORT",
        t1, t15, t5,
        struct, sweep, gap, ob, entry
    )

    if long_score > short_score:

        bias = "LONG BIAS"
        best_score = long_score
        direction = "LONG"

    elif short_score > long_score:

        bias = "SHORT BIAS"
        best_score = short_score
        direction = "SHORT"

    else:

        bias = "NEUTRAL"
        best_score = long_score
        direction = "WAIT"

    aligned = (
        (
            direction == "LONG"
            and t1 == t15 == t5 == "BULLISH"
            and entry == "LONG"
        )
        or
        (
            direction == "SHORT"
            and t1 == t15 == t5 == "BEARISH"
            and entry == "SHORT"
        )
    )

    final_signal = "WAIT"

    if aligned and best_score >= MIN_SCORE:
        final_signal = direction

    levels = {
        "Entry": None,
        "Stop Loss": None,
        "Target 1 (1:2)": None,
        "Target 2 (1:3)": None,
        "Target 3 (1:4)": None,
        "Risk per unit": None
    }

    if final_signal in ["LONG", "SHORT"]:

        atr = atr_value(df5)

        if atr > 0:

            calculated = risk_levels(
                df5,
                final_signal,
                atr
            )

            if calculated:
                levels = calculated
            else:
                final_signal = "WAIT"

        else:
            final_signal = "WAIT"

    reason = "Trend/entry not aligned or score below 70"

    if final_signal in ["LONG", "SHORT"]:
        reason = "Trend + Pullback + SMC confirmation"

    return {
        "Coin": pair,
        "Signal": final_signal,
        "Bias": bias,
        "Quality Score": f"{best_score}/100",
        "Reason": reason,
        "1H Trend": t1,
        "15M Trend": t15,
        "5M Trend": t5,
        "Entry Type": entry_type,
        "15M Structure": struct,
        "Liquidity Sweep": sweep,
        "5M FVG": gap,
        "5M Order Block": ob,
        **levels
    }


# -----------------------------
# APP SCREEN
# -----------------------------

st.info(
    "हा Scanner फक्त सिग्नल देतो. "
    "स्वतः ट्रेड उघडत नाही."
)

if st.button("LOAD FUTURES COINS"):

    try:

        with st.spinner("Loading CoinDCX market data..."):

            market = load_market()

            st.session_state["market"] = market

        st.success(
            f"{len(market)} active USDT Futures coins loaded."
        )

    except Exception as e:

        st.error(
            f"Market loading error: {e}"
        )


if "market" in st.session_state:

    market = st.session_state["market"]

    st.subheader("Coin Selection")

    mode = st.radio(
        "Scan mode",
        ["TOP 10 COINS", "SELECT 2 COINS"],
        horizontal=True
    )

    if mode == "TOP 10 COINS":

        selected = market.head(10)["Coin"].tolist()

        st.dataframe(
            market.head(10),
            use_container_width=True,
            hide_index=True
        )

    else:

        selected = st.multiselect(
            "Choose any 2 Futures Coins",
            market["Coin"].tolist(),
            max_selections=2
        )

    st.caption(
        "Minimum Quality Score: 70 / 100"
    )

    if st.button("START SCAN", type="primary"):

        if not selected:

            st.warning("Please select coins.")

        else:

            results = []

            progress = st.progress(0)
            status = st.empty()

            for i, coin in enumerate(selected):

                status.write(
                    f"Scanning {coin}..."
                )

                try:

                    result = scan_coin(coin)

                    if result:
                        results.append(result)

                except Exception as e:

                    st.warning(
                        f"{coin}: {e}"
                    )

                progress.progress(
                    (i + 1) / len(selected)
                )

                time.sleep(0.2)

            status.success("Scan completed.")

            if results:

                result_df = pd.DataFrame(results)

                st.subheader("Scan Results")

                st.dataframe(
                    result_df,
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "DOWNLOAD RESULTS CSV",
                    result_df.to_csv(index=False),
                    file_name="trade_scanner_results.csv",
                    mime="text/csv"
                )

                a, b, c = st.columns(3)

                a.metric(
                    "LONG",
                    int((result_df["Signal"] == "LONG").sum())
                )

                b.metric(
                    "SHORT",
                    int((result_df["Signal"] == "SHORT").sum())
                )

                c.metric(
                    "WAIT",
                    int((result_df["Signal"] == "WAIT").sum())
                )

            else:

                st.warning(
                    "No complete candle data found. Please scan again."
                )


st.divider()

st.caption(
    "Risk:Reward targets are theoretical and exclude fees/slippage. "
    "Quality Score is not win probability. "
    "SMC rules are simplified approximations. "
    "Backtest and paper trade before live trading."
)
