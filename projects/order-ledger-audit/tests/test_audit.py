import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from audit import COLUMNS, compare


ROOT = Path(__file__).resolve().parents[1]
ORDERS = ROOT / "fixtures" / "orders.synthetic.csv"
SETTLEMENTS = ROOT / "fixtures" / "settlements.synthetic.csv"


class ReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = compare(ORDERS, SETTLEMENTS)
        cls.by_pair = {
            (row["order_id"], row["currency"]): row for row in cls.report["records"]
        }

    def test_partial_refunds_and_exact_repeat(self):
        row = self.by_pair["O-100", "USD"]
        self.assertEqual(row["status"], "matched")
        self.assertEqual(row["expected_refunded"], 3500)
        self.assertEqual(row["observed_refunded"], 3500)
        self.assertEqual(row["source_event_ids"]["settlements"], ["set-1", "set-2"])
        self.assertEqual(self.report["summary"]["input_issues"]["duplicate_row"], 1)

    def test_equal_net_balances_can_hide_errors(self):
        row = self.by_pair["O-101", "USD"]
        expected_net = row["expected_captured"] - row["expected_refunded"]
        observed_net = row["observed_captured"] - row["observed_refunded"]
        self.assertEqual(expected_net, observed_net)
        self.assertEqual(row["capture_delta_minor"], -500)
        self.assertEqual(row["refund_delta_minor"], -500)
        self.assertEqual(row["status"], "review")

    def test_same_amount_in_wrong_currency_stays_separate(self):
        hkd = self.by_pair["O-102", "HKD"]
        usd = self.by_pair["O-102", "USD"]
        self.assertIn("currency_mismatch", hkd["reasons"])
        self.assertIn("missing_settlement", hkd["reasons"])
        self.assertIn("currency_mismatch", usd["reasons"])
        self.assertIn("unexpected_settlement", usd["reasons"])
        self.assertEqual(hkd["observed_captured"], 0)

    def test_conflicting_ids_and_invalid_sign_are_excluded(self):
        conflict = self.by_pair["O-105", "JPY"]
        self.assertEqual(conflict["observed_captured"], 0)
        self.assertIn("source_row_excluded", conflict["reasons"])
        self.assertEqual(self.report["summary"]["input_issues"]["conflicting_event_id"], 2)
        signed = self.by_pair["O-107", "USD"]
        self.assertEqual(signed["observed_refunded"], 0)
        self.assertEqual(signed["status"], "review")
        self.assertEqual(self.report["summary"]["input_issues"]["invalid_row"], 1)

    def test_balanced_ledger_can_still_contain_an_over_refund(self):
        row = self.by_pair["O-106", "USD"]
        self.assertEqual(row["refund_delta_minor"], 0)
        self.assertIn("orders_refund_exceeds_capture", row["reasons"])
        self.assertIn("settlements_refund_exceeds_capture", row["reasons"])

    def test_zero_findings_for_clean_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clean.csv"
            path.write_text(",".join(COLUMNS) + "\nx,order,GBP,capture,475\n", encoding="utf-8")
            report = compare(path, path)
        self.assertEqual(report["summary"]["matched"], 1)
        self.assertEqual(report["input_issues"], [])

    def test_cli_returns_findings_in_json_with_exit_one(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "audit.py"), str(ORDERS), str(SETTLEMENTS),
             "--fail-on-findings"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.report)


if __name__ == "__main__":
    unittest.main()
