import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from xml.etree import ElementTree

from gapmap import chart, compare, describe, main, measure, stamp, sweep

ROOT = Path(__file__).parent


def example():
    return json.loads((ROOT / "example.json").read_bytes())


class GapTests(unittest.TestCase):
    def test_example(self):
        r = measure(example())
        self.assertEqual(r["leading_ms"], 35000)
        self.assertEqual(r["covered_ms"], 288000)
        self.assertEqual(r["between_ms"], 82000)
        self.assertEqual(r["observed_ms"], 405000)
        self.assertEqual(r["after_update_ms"], 80000)
        self.assertEqual(r["peak_jobs"], 3)
        self.assertEqual(r["job_sum_ms"], 468000)
        self.assertEqual(r["overlap_ms"], 180000)

    def test_adjacent_jobs(self):
        self.assertEqual(sweep([(1, 5), (5, 8)]), [[1, 8, 1]])

    def test_random_intervals_match_small_discrete_clock(self):
        rand = random.Random(790)
        for _ in range(400):
            times = [
                sorted(rand.choices(range(25), k=2)) for _ in range(rand.randint(1, 30))
            ]
            spans = sweep(times)
            expected = [sum(a <= t < b for a, b in times) for t in range(25)]
            actual = [0] * 25
            for a, b, n in spans:
                self.assertEqual(actual[a:b], [0] * (b - a))
                actual[a:b] = [n] * (b - a)
            self.assertEqual(actual, expected)

    def test_zero_duration(self):
        run = example()
        job = run["jobs"][0]
        job["completedAt"] = job["startedAt"]
        r = measure({"jobs": [job]})
        self.assertEqual(r["peak_jobs"], 0)
        self.assertEqual(r["observed_ms"], 0)
        ElementTree.fromstring(chart(r))

    def test_rest_missing_anchor_and_skipped(self):
        r = measure(
            {
                "jobs": [
                    {"conclusion": "skipped"},
                    {
                        "started_at": "2026-06-20T11:00:00+01:00",
                        "completed_at": "2026-06-20T10:00:00.125Z",
                    },
                ]
            }
        )
        self.assertIsNone(r["leading_ms"])
        self.assertIsNone(r["after_update_ms"])
        self.assertEqual(r["covered_ms"], 125)
        self.assertEqual(r["skipped"], 1)

    def test_rerun(self):
        r = measure({**example(), "attempt": 2})
        self.assertEqual(r["leading_ms"], 34000)
        self.assertEqual(r["anchor"], "started")
        with self.assertRaises(ValueError):
            compare(r, [measure(example())])

    def test_median(self):
        current = measure(example())
        earlier = measure(json.loads((ROOT / "previous.json").read_bytes()))
        result = compare(current, [current, earlier])
        self.assertEqual(result["median_ms"]["between_ms"], 48500)
        self.assertIn("+33.5s", describe(result, True))

    def test_invalid(self):
        for run in [
            {"jobs": []},
            {"jobs": [{"conclusion": "skipped"}]},
            {"jobs": [{}]},
            {"jobs": [{"startedAt": "not a date"}]},
            {
                "jobs": [
                    {
                        "startedAt": "2026-06-21T00:00:00Z",
                        "completedAt": "2026-06-20T00:00:00Z",
                    }
                ]
            },
            {**example(), "total_count": 200},
            {**example(), "status": "queued"},
            {**example(), "createdAt": "2026-07-01T00:00:00Z"},
        ]:
            with self.assertRaises(ValueError):
                measure(run)

    def test_mixed(self):
        for key, numbers in [
            ("run_id", (1, 2)),
            ("run_attempt", (1, 2)),
            ("id", (1, 1)),
        ]:
            run = example()
            for i, n in enumerate(numbers):
                run["jobs"][i][key] = n
            with self.assertRaises(ValueError):
                measure(run)

    def test_timezone_required(self):
        with self.assertRaises(ValueError):
            stamp({"t": "2026-06-20T12:00:00"}, "t")

    def test_update_before_end(self):
        r = measure({**example(), "updatedAt": "2026-06-20T10:01:00Z"})
        self.assertIsNone(r["after_update_ms"])
        self.assertTrue(r["warnings"])

    def test_no_names_ids_or_timestamps(self):
        run = example()
        run["jobs"][0]["name"] = "<script>private-company</script>"
        run["jobs"][0]["databaseId"] = 4777123456789
        report = measure(run)
        svg = chart(report)
        ElementTree.fromstring(svg)
        for text in (svg, describe(report), json.dumps(report)):
            for secret in ("private-company", "2026-06", "4777123456789"):
                self.assertNotIn(secret, text)

    def test_create_svg_exclusively(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            target = Path(folder, "chart.svg")
            args = [str(ROOT / "example.json"), "--svg", str(target)]
            self.assertEqual(main(args), 0)
            original = target.read_bytes()
            self.assertEqual(main(args), 2)
            self.assertEqual(target.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
