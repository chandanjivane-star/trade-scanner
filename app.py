
def get_candles(pair, interval, limit):

    now = int(time.time())

    resolution_map = {
        5: "5",
        60: "60"
    }

    if interval not in resolution_map:
        raise ValueError("Unsupported candle interval")

    resolution = resolution_map[interval]

    from_time = now - (interval * 60 * (limit + 2))

    params = {
        "pair": pair,
        "from": from_time,
        "to": now,
        "resolution": resolution,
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

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = df.dropna(subset=required)

    if "time" in df.columns:
        df = df.sort_values("time")

    elif "timestamp" in df.columns:
        df = df.sort_values("timestamp")

    return df.tail(limit).reset_index(drop=True)
