import datetime as dt
import io
import json
import math
import unittest
from unittest.mock import patch

from update import (
    CURRENCIES, DAY, DOC, analyze, build_outputs, expected_publication,
    main, parse_ecb_csv, publication_day, rsi, years_before,
)

END = dt.date(2026, 11, 27)
NOW = dt.datetime(2026, 11, 28, 11, tzinfo=dt.timezone.utc)
HEADER = "Date,USD,JPY,GBP,KRW,\n"
OFFICIAL = "2026-11-27,1.0957,174.81,0.83504,1462.65,\n"


class SourceChecks(unittest.TestCase):
    def test_ecb_actual_reference_quotes_and_units(self):
        rows, quality = parse_ecb_csv(io.StringIO(HEADER + OFFICIAL))
        self.assertEqual(quality["latest_eur_quotes"]["KRW"], 1462.65)
        self.assertAlmostEqual(rows[0]["USD"], 1334.9000638861005)
        self.assertAlmostEqual(rows[0]["JPY"], 836.7084262914021)
        self.assertAlmostEqual(rows[0]["GBP"], 1751.5927380724277)

    def test_duplicates_and_partial_dates(self):
        source = HEADER + OFFICIAL + OFFICIAL + "2026-11-26,1.1,,0.9,1400,\n"
        rows, quality = parse_ecb_csv(io.StringIO(source))
        self.assertEqual(len(rows), 1)
        self.assertEqual(quality["duplicate_dates"], ["2026-11-27"])
        self.assertEqual(quality["invalid_dates"], ["2026-11-26"])
        with self.assertRaisesRegex(ValueError, "중복"):
            parse_ecb_csv(io.StringIO(source + OFFICIAL.replace("1462.65", "1462.85")))

    def test_invalid_values_and_schema(self):
        for invalid in ("NaN", "INF", "0", "-1"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "유효한"):
                parse_ecb_csv(io.StringIO(HEADER + OFFICIAL.replace("174.81", invalid)))
        with self.assertRaisesRegex(ValueError, "필수"):
            parse_ecb_csv(io.StringIO("Date,KRW\n"))

    def test_publication_cutoff_and_target_holidays(self):
        for date in (dt.date(2026, 4, 3), dt.date(2026, 4, 6), dt.date(2026, 12, 25)):
            self.assertFalse(publication_day(date))
        self.assertTrue(publication_day(dt.date(2026, 12, 24)))
        def clock(day, hour):
            return dt.datetime(2026, 11, day, hour, tzinfo=dt.timezone.utc)
        self.assertEqual(expected_publication(clock(30, 0)), END)
        self.assertEqual(expected_publication(clock(30, 17)), dt.date(2026, 11, 30))
        self.assertEqual(years_before(dt.date(2024, 2, 29), 1), dt.date(2023, 2, 28))


class CalculationChecks(unittest.TestCase):
    def test_wilder_reference_and_edges(self):
        quotes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
                  45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00]
        self.assertAlmostEqual(rsi(quotes[:15]), 70.46, places=2)
        self.assertAlmostEqual(rsi(quotes), 66.25, places=2)
        self.assertEqual(rsi(list(range(30, 0, -1))), 0)
        with self.assertRaises(ValueError):
            rsi([1] * 14)

    def test_existing_deployed_prices_against_independent_formulas(self):
        rows = json.loads((DOC / "prices.json").read_text(encoding="utf-8"))
        end = dt.date.fromisoformat(rows[-1]["date"])
        for code in CURRENCIES:
            with self.subTest(code=code):
                prices = [row[code] for row in rows]
                result = analyze(rows, code)
                for n in (20, 60, 120, 200):
                    self.assertAlmostEqual(result["ma"][str(n)], sum(prices[-n:]) / n, places=9)
                for n in (1, 3, 5):
                    cutoff = end.replace(year=end.year - n)
                    window = sorted(row[code] for row in rows if row["date"] >= str(cutoff))
                    from bisect import bisect_right
                    self.assertEqual(result["history"][str(n)]["count"], len(window))
                    self.assertAlmostEqual(result["history"][str(n)]["percentile"],
                                           100 * bisect_right(window, prices[-1]) / len(window))
                logs = [math.log(price) for price in prices[-253:]]
                returns = [logs[i] - logs[i - 1] for i in range(1, len(logs))]
                mean = sum(returns) / len(returns)
                expected = math.sqrt(252 * sum((x-mean)**2 for x in returns) / 251)
                self.assertAlmostEqual(result["volatility"], expected, places=12)
                self.assertAlmostEqual(result["forecast"]["1년"]["high"], prices[-1]*math.exp(expected))


class PublicationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start = dt.date(2021, 6, 15)
        dates = [start+i*DAY for i in range((END-start).days+1)]
        cls.rows = [
            {"date": str(date), **{code: 1000 + i/10 for code in CURRENCIES}}
            for i, date in enumerate(dates) if publication_day(date)
        ]
        cls.quality = parse_ecb_csv(io.StringIO(HEADER + OFFICIAL))[1]

    def test_previous_week_reconstruction_and_preserved_publication(self):
        first = build_outputs(self.rows, self.quality, NOW, [])
        prior = first["latest.json"]["previous_week"]
        self.assertEqual((prior["date"], prior["kind"]), ("2026-11-20", "recalculated"))
        self.assertNotEqual(prior["currencies"]["USD"]["rate"], first["latest.json"]["currencies"]["USD"]["rate"])
        prior_entry = {"date": prior["date"], "currencies": prior["currencies"]}
        next_run = build_outputs(self.rows, self.quality, NOW, [prior_entry, *first["history.json"]])
        self.assertEqual(len(next_run["history.json"]), 2)
        self.assertEqual(next_run["history.json"][0], prior_entry)
        self.assertEqual(next_run["latest.json"]["previous_week"]["kind"], "published")

    def test_stale_rollback_and_missing_latest_or_recent(self):
        cases = [
            (self.rows, self.quality, NOW + 3*DAY, None, "지연"),
            (self.rows, self.quality, NOW, "2026-11-30", "과거"),
            (self.rows, dict(self.quality, latest_source_date="2026-11-28"), NOW, None, "최신"),
            ([row for row in self.rows if row["date"] != "2026-11-23"], self.quality, NOW, None, "누락"),
        ]
        for rows, quality, now, last, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                build_outputs(rows, quality, now, [], last)

    def test_failed_collection_leaves_previous_data_intact(self):
        with patch("update.collect", side_effect=ValueError("ECB")), \
             patch("update.TemporaryDirectory") as stage, patch("update.read_json") as read:
            with self.assertRaisesRegex(ValueError, "ECB"):
                main()
            stage.assert_not_called()
            read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
