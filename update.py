import calendar
import csv
import datetime as dt
import io
import json
import math
import statistics as st
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).parent
DOC = ROOT / "docs"
SOURCE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
CURRENCIES = ("USD", "JPY", "GBP")
MA_WINDOWS = (20, 60, 120, 200)
STRATEGY = {
    "매수": ((-0.03, -0.01), (-0.07, -0.04), (-0.12, -0.08)),
    "매도": ((0.04, 0.06), (0.09, 0.12), (0.15, 0.20)),
}
WEIGHTS = (20, 30, 50)
DAY = dt.timedelta(days=1)


def years_before(day, years):
    year = day.year - years
    return day.replace(year=year, day=min(day.day, calendar.monthrange(year, day.month)[1]))


def parse_ecb_csv(stream):
    reader = csv.DictReader(stream)
    required = {"Date", "KRW", *CURRENCIES}
    if not required.issubset(reader.fieldnames or ()) or any(
        reader.fieldnames.count(field) != 1 for field in required
    ):
        raise ValueError("ECB CSV의 필수 날짜·통화 열이 없거나 중복되었습니다")

    observations = {}
    invalid = set()
    duplicates = set()
    for row in reader:
        date = dt.date.fromisoformat(row["Date"])
        try:
            raw = {code: float(row[code]) for code in ("KRW", *CURRENCIES)}
            if not all(math.isfinite(value) and value > 0 for value in raw.values()):
                raise ValueError("통화값은 유한한 양수여야 합니다")
            cross = {code: raw["KRW"] / raw[code] for code in CURRENCIES}
            cross["JPY"] *= 100
            if not all(math.isfinite(value) and value > 0 for value in cross.values()):
                raise ValueError("교차환율은 유한한 양수여야 합니다")
        except (TypeError, ValueError, OverflowError):
            invalid.add(date)
            continue

        if date in observations:
            if observations[date][1] != raw:
                raise ValueError(f"ECB 원본에 서로 다른 환율이 중복되었습니다 ({date})")
            duplicates.add(date)
        observations[date] = ({"date": date.isoformat(), **cross}, raw)

    if not observations:
        raise ValueError("ECB 원본에서 유효한 교차환율을 찾을 수 없습니다")
    ordered = sorted(observations)
    latest = ordered[-1]
    return [observations[date][0] for date in ordered], {
        "latest_eur_quotes": observations[latest][1],
        "latest_source_date": max({latest, *invalid}).isoformat(),
        "invalid_dates": sorted(date.isoformat() for date in invalid),
        "duplicate_dates": sorted(date.isoformat() for date in duplicates),
    }


def collect():
    for attempt in range(3):
        try:
            request = urllib.request.Request(SOURCE, headers={"User-Agent": "Global FX Dashboard/1.1"})
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(files) != 1:
            raise ValueError("ECB ZIP에서 단일 CSV를 찾을 수 없습니다")
        with archive.open(files[0]) as binary:
            with io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as stream:
                return parse_ecb_csv(stream)


def target_holiday(day):
    if (day.month, day.day) in {(1, 1), (5, 1), (12, 25), (12, 26)}:
        return True
    # Gregorian Easter, used for Good Friday and Easter Monday.
    year = day.year
    a, (b, c) = year % 19, divmod(year, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    weekday = (32 + 2 * e + 2 * i - h - k) % 7
    correction = (a + 11 * h + 22 * weekday) // 451
    month, index = divmod(h + weekday - 7 * correction + 114, 31)
    easter = dt.date(year, month, index + 1)
    return day in {easter - 2 * DAY, easter + DAY}


def publication_day(day):
    return day.weekday() < 5 and not target_holiday(day)


def expected_publication(now):
    utc = now.astimezone(dt.timezone.utc)
    # A fixed 17:00 UTC check allows for daylight-saving time and publication latency.
    expected = utc.date() if utc.hour >= 17 else utc.date() - DAY
    while not publication_day(expected):
        expected -= DAY
    return expected


def validate_collection(rows, quality, now, previous_date=None):
    dates = {dt.date.fromisoformat(row["date"]) for row in rows}
    end = max(dates)
    start = years_before(end, 5)
    if min(dates) > start or len(dates) < 1250:
        raise ValueError("ECB 자료가 5년 지표를 산출하기에 부족합니다")
    if end > now.astimezone(dt.timezone.utc).date():
        raise ValueError("미래 날짜가 ECB 자료에 포함되어 있습니다")
    if previous_date and end < dt.date.fromisoformat(previous_date):
        raise ValueError("ECB 기준일이 기존 배포보다 과거입니다")
    expected = expected_publication(now)
    if end < expected or end.isoformat() != quality["latest_source_date"]:
        raise ValueError(f"ECB 원본 갱신 지연 또는 최신 통화 누락 (유효 {end}, 기대 {expected})")

    missing = []
    day = start
    while day <= end:
        if publication_day(day) and day not in dates:
            missing.append(day.isoformat())
        day += DAY
    lookback = (end - 30 * DAY).isoformat()
    recent_issues = sorted({day for day in missing + quality["invalid_dates"] if day >= lookback})
    if recent_issues:
        raise ValueError(f"최근 30일 ECB 관측 누락/오류: {', '.join(recent_issues)}")
    return {
        "expected_date": expected.isoformat(),
        "missing_sessions": missing,
        "invalid_sessions": [day for day in quality["invalid_dates"] if day >= start.isoformat()],
        "duplicate_sessions": [day for day in quality["duplicate_dates"] if day >= start.isoformat()],
        "eur_quotes": quality["latest_eur_quotes"],
    }


def rsi(values):
    changes = [right - left for left, right in zip(values, values[1:])]
    if len(changes) < 14:
        raise ValueError("RSI(14) 계산에 15개 관측치가 필요합니다")
    gain = st.mean(max(value, 0) for value in changes[:14])
    loss = st.mean(max(-value, 0) for value in changes[:14])
    for value in changes[14:]:
        gain = (13 * gain + max(value, 0)) / 14
        loss = (13 * loss + max(-value, 0)) / 14
    if loss == 0:
        return 50 if gain == 0 else 100
    return 100 - 100 / (1 + gain / loss)


def trade_bands(price):
    return [
        {
            "side": side, "step": step, "weight": weight,
            "low": price * (1 + low), "high": price * (1 + high),
            "low_offset": low, "high_offset": high,
        }
        for side, offsets in STRATEGY.items()
        for step, (weight, (low, high)) in enumerate(zip(WEIGHTS, offsets), 1)
    ]


def analyze(rows, currency):
    values = [row[currency] for row in rows]
    end = dt.date.fromisoformat(rows[-1]["date"])
    if len(values) < 253 or rows[0]["date"] > years_before(end, 5).isoformat():
        raise ValueError("지표 계산에 충분한 관측치가 없습니다")
    price = values[-1]
    averages = {str(n): st.mean(values[-n:]) for n in MA_WINDOWS}
    history = {}
    for years in (1, 3, 5):
        start = years_before(end, years).isoformat()
        window = [row[currency] for row in rows if row["date"] >= start]
        history[str(years)] = {
            "min": min(window), "max": max(window), "count": len(window),
            "percentile": 100 * sum(value <= price for value in window) / len(window),
        }

    returns = [math.log(right / left) for left, right in zip(values[-253:-1], values[-252:])]
    volatility = st.stdev(returns) * math.sqrt(252)
    forecasts = {}
    for label, years in (("3개월", 0.25), ("6개월", 0.5), ("1년", 1), ("3년", 3)):
        width = volatility * math.sqrt(years)
        forecasts[label] = {
            "low": price * math.exp(-width), "high": price * math.exp(width),
            "direction": "중립", "note": "무추세 변동성 시나리오",
        }

    percentile = history["1"]["percentile"]
    average = averages["20"]
    buy = percentile <= 20 and price >= average
    sell = percentile >= 80 and price < average
    signal = "분할매수 검토" if buy else "분할매도 검토" if sell else "관망"
    return {
        "rate": price, "week": 100 * (price / values[-6] - 1),
        "month": 100 * (price / values[-22] - 1), "ma": averages,
        "rsi": rsi(values), "volatility": volatility, "history": history,
        "support": min(values[-20:]), "resistance": max(values[-20:]),
        "forecast": forecasts, "signal": signal, "bands": trade_bands(price),
        "decision": {
            "buy": buy, "sell": sell, "sma20_gap": price - average,
            "low_percentile": 20, "high_percentile": 80,
        },
    }


def previous_week(rows, end, saved):
    monday = end - dt.timedelta(days=end.weekday())
    lower, upper = (monday - 7 * DAY).isoformat(), monday.isoformat()
    prior_rows = [row for row in rows if row["date"] < upper]
    if not prior_rows or prior_rows[-1]["date"] < lower:
        return None
    prior_date = prior_rows[-1]["date"]
    if prior_date in saved:
        entry = saved[prior_date]
        return {"date": prior_date, "kind": "published", "currencies": entry["currencies"]}
    if prior_rows[0]["date"] > years_before(dt.date.fromisoformat(prior_date), 5).isoformat():
        return None
    return {
        "date": prior_date, "kind": "recalculated",
        "currencies": {code: analyze(prior_rows, code) for code in CURRENCIES},
    }


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def build_outputs(rows, quality, now, history, previous_date=None):
    saved = {entry["date"]: entry for entry in history}
    end = dt.date.fromisoformat(rows[-1]["date"])
    checks = validate_collection(rows, quality, now, max(
        (date for date in [previous_date, *saved] if date), default=None
    ))
    result = {
        "version": "1.1", "date": end.isoformat(), "updated": now.isoformat(),
        "source": SOURCE, "quality": checks,
        "currencies": {code: analyze(rows, code) for code in CURRENCIES},
    }
    comparison = previous_week(rows, end, saved)
    prior_dates = [date for date in saved if date < end.isoformat()]
    result["previous"] = max(prior_dates, default=None)
    result["previous_week"] = comparison
    # Preserve one published snapshot per ECB date, including same-date revisions.
    saved[result["date"]] = {key: value for key, value in result.items() if key != "previous_week"}
    return {
        "history.json": [saved[date] for date in sorted(saved)],
        "prices.json": rows[-1400:],
        "latest.json": result,
    }


def main():
    rows, quality = collect()
    now = dt.datetime.now(dt.timezone.utc)
    history = read_json(DOC / "history.json", [])
    latest = read_json(DOC / "latest.json", {})
    outputs = build_outputs(rows, quality, now, history, latest.get("date"))
    DOC.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=DOC) as temporary:
        stage = Path(temporary)
        for name, payload in outputs.items():
            (stage / name).write_text(
                json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8"
            )
        for name in outputs:
            (stage / name).replace(DOC / name)
    print(f"ECB {outputs['latest.json']['date']}: {len(rows)} valid observations")


if __name__ == "__main__":
    main()
