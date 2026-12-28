import itertools
import json
from pathlib import Path
import unittest
from matrix import plan

P = json.loads((Path(__file__).resolve().parent / "protocol.json").read_text())

class PlannerTests(unittest.TestCase):
    def test_default_is_reference_only_single_socket_single_sequence(self):
        rows = plan(P)
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(r["backend_role"] == "reference" and
                            r["socket_mode"] == "one" and
                            r["concurrent_sequences"] == 1 for r in rows))

    def test_all_subsets_bounded_and_unique(self):
        for dual, concurrent, candidate in itertools.product([False, True], repeat=3):
            rows = plan(P, dual_socket=dual, concurrent=concurrent, candidate=candidate)
            self.assertEqual(len(rows), 6 * (1 + dual) * (1 + concurrent) * (1 + candidate))
            self.assertEqual(len({r["id"] for r in rows}), len(rows))
            self.assertLessEqual(len(rows), 48)
            self.assertTrue(all(r["status"] == "HOLD_NO_RUN_AUTHORITY" for r in rows))
            self.assertTrue(all(r["predict_tokens"] == 32 for r in rows))

    def test_matched_pairs_and_alternation(self):
        rows = plan(P, dual_socket=True, concurrent=True, candidate=True)
        for a, b in zip(rows[::2], rows[1::2]):
            keys = ("context_capacity", "concurrent_sequences", "socket_mode", "repeat")
            self.assertEqual(tuple(a[k] for k in keys), tuple(b[k] for k in keys))
            self.assertEqual({a["backend_role"], b["backend_role"]}, {"reference", "candidate"})
        self.assertNotEqual(rows[0]["backend_role"], rows[2]["backend_role"])

    def test_budget_guard(self):
        p = {**P, "budgets": {**P["budgets"], "timed_run_max": 5}}
        with self.assertRaises(ValueError):
            plan(p)

if __name__ == "__main__":
    unittest.main()
