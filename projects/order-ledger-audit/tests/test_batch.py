import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from batch_audit import Window, connect, explain, reconcile, utc_timestamp
from benchmark import run_benchmark


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ORDERS = FIXTURES / "orders.window.csv"
SETTLEMENTS = FIXTURES / "settlements.window.csv"
START = "2026-10-01T00:00:00Z"
END = "2026-11-01T00:00:00Z"


class WindowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "audit.db"
        self.early = Window.parse(START, END, END)
        self.later = Window.parse(START, END, "2026-11-01T12:00:00Z")

    def test_cutoff_reclassifies_only_when_settlement_is_available(self):
        with closing(connect(self.path)) as db:
            early = reconcile(db, ORDERS, SETTLEMENTS, self.early)
            later = reconcile(db, ORDERS, SETTLEMENTS, self.later)
            first = {row["order_id"]: row for row in early["records"]}
            second = {row["order_id"]: row for row in later["records"]}
            self.assertEqual(first["LATE"]["reasons"], ["missing_settlement", "capture_total_differs"])
            self.assertEqual(second["LATE"]["status"], "matched")
            self.assertEqual(first["PAST-REFUND"]["status"], "matched")
            self.assertNotIn("NEXT", first)
            self.assertNotIn("NEXT", second)
            self.assertEqual(later["summary"]["input_issues"], {"duplicate_row": 1})
            self.assertNotEqual(early["run_id"], later["run_id"])
            self.assertEqual(reconcile(db, ORDERS, SETTLEMENTS, self.early), early)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_runs").fetchone()[0], 2)

    def test_row_lineage_excludes_future_settlement_at_earlier_cutoff(self):
        with closing(connect(self.path)) as db:
            early = reconcile(db, ORDERS, SETTLEMENTS, self.early)
            later = reconcile(db, ORDERS, SETTLEMENTS, self.later)
            self.assertEqual(early["manifest"]["source_sha256"]["orders"], hashlib.sha256(ORDERS.read_bytes()).hexdigest())
            first = explain(db, early["run_id"], "LATE")
            second = explain(db, later["run_id"], "LATE")
            self.assertEqual([(row["source"], row["input_line"]) for row in first["source_rows"]], [("orders", 2)])
            self.assertEqual([row["disposition"] for row in second["source_rows"]], ["accepted", "accepted", "duplicate_row"])
            with self.assertRaisesRegex(ValueError, "no visible"):
                explain(db, later["run_id"], "NEXT")

    def test_parallel_replay_leaves_one_run_and_seven_rows(self):
        with closing(connect(self.path)):
            pass

        def run():
            with closing(connect(self.path)) as db:
                return reconcile(db, ORDERS, SETTLEMENTS, self.later)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [future.result() for future in (pool.submit(run), pool.submit(run))]
        self.assertEqual(first, second)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_runs").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM input_rows").fetchone()[0], 7)

    def test_failed_second_export_rolls_back_first_export_and_run(self):
        invalid = self.path.with_name("invalid.csv")
        invalid.write_text("wrong,header\n", encoding="utf-8")
        with closing(connect(self.path)) as db:
            with self.assertRaisesRegex(ValueError, "settlements export header"):
                reconcile(db, ORDERS, invalid, self.early)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_runs").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM input_rows").fetchone()[0], 0)
            self.assertEqual(reconcile(db, ORDERS, SETTLEMENTS, self.early)["summary"]["review"], 1)

    def test_equivalent_offsets_have_same_identity(self):
        with closing(connect(self.path)) as db:
            first = reconcile(db, ORDERS, SETTLEMENTS, self.early)
            offset = Window.parse("2026-10-01T08:00:00+08:00", END, END)
            self.assertEqual(reconcile(db, ORDERS, SETTLEMENTS, offset)["run_id"], first["run_id"])

    def test_invalid_timestamp_and_reversed_window(self):
        for value in ("2026-10-01T00:00:00", "2026-10-01T00:00:00+01:99", "2026-02-30T00:00:00Z"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                utc_timestamp(value)
        with self.assertRaisesRegex(ValueError, "start must precede"):
            Window.parse(END, START, END)


class BenchmarkTests(unittest.TestCase):
    def test_planted_truth_and_late_arrivals(self):
        result = run_benchmark(200, 2027)
        self.assertEqual(result["early"]["decisions"]["net_only"]["false_negative"], 10)
        self.assertEqual(result["early"]["decisions"]["gross_and_lineage"]["true_positive"], 60)
        self.assertEqual(result["early"]["decisions"]["gross_and_lineage"]["false_positive"], 0)
        self.assertEqual(result["later"]["decisions"]["gross_and_lineage"]["true_positive"], 50)
        self.assertTrue(result["early_snapshot_replayed"])


if __name__ == "__main__":
    unittest.main()
