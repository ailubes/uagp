#!/usr/bin/env python3
"""SPORT-001: deterministic illustrative allocation, not a payment system.

All monetary inputs/outputs are nonnegative integer minor units; data must be
synthetic or independently verified and lawfully aggregated before use.
"""
from fractions import Fraction
import unittest

WEIGHTS = {"base": 10, "active": 35, "activity": 20,
           "retained": 15, "priority_months": 15, "quality": 5}


def nat(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name}: expected nonnegative integer")
    return value


def allocate(pool, rows, weights=WEIGHTS):
    """Return (allocations, reserve). Only rows with eligible=True participate.

    A zero-denominator metric stays in reserve. Caps are the lesser of verified
    unfunded eligible cost and the published concentration ceiling. Redistribute
    cap residual proportional to uncapped recipients' original scores; do not
    spend a zero-denominator reserve. Round down then use largest remainder,
    breaking ties by stable recipient ID. No discretionary overrides.
    """
    nat(pool, "pool")
    if set(weights) != set(WEIGHTS) or sum(
        nat(w, k) for k, w in weights.items()
    ) != 100:
        raise ValueError("weights must cover all six metrics and sum to 100")
    seen = set()
    scores, caps, allocation = {}, {}, {}
    eligible = {}
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("invalid or duplicate recipient ID")
        seen.add(key)
        if type(row["eligible"]) is not bool:
            raise ValueError("eligible must be explicitly true or false")
        allocation[key] = 0
        cap = nat(row["cap"], "cap")
        metrics = {m: nat(row[m], m) for m in weights if m != "base"}
        if metrics["retained"] > metrics["active"]:
            raise ValueError("retained exceeds active")
        if metrics["quality"] > 100:
            raise ValueError("quality must be from 0 to 100")
        if row["eligible"]:
            eligible[key] = {"base": 1, **metrics}
            scores[key], caps[key] = Fraction(0), cap
    for metric, weight in weights.items():
        denominator = sum(row[metric] for row in eligible.values())
        if not denominator:
            continue
        for key, row in eligible.items():
            scores[key] += Fraction(pool * weight * row[metric],
                                    100 * denominator)
    spendable = int(sum(scores.values()))
    # Preserve the zero-denominator reserve; do not allocate above recipient cap.
    remaining = spendable
    active = {key for key in scores if scores[key] > 0 and caps[key] > 0}
    exact = {key: Fraction(0) for key in scores}
    while active and remaining:
        total = sum(scores[k] for k in active)
        proposed = {k: Fraction(remaining) * scores[k] / total for k in active}
        saturated = {k for k in active if proposed[k] >= caps[k]}
        if not saturated:
            exact.update(proposed)
            remaining = 0
            break
        for k in saturated:
            exact[k] = Fraction(caps[k])
            remaining -= caps[k]
        active -= saturated
    for k, v in exact.items():
        allocation[k] = int(v)
    rounding = int(sum(exact.values())) - sum(allocation.values())
    order = sorted(exact, key=lambda k: (-(exact[k] - int(exact[k])), k))
    for k in order[:rounding]:
        allocation[k] += 1
    reserve = pool - sum(allocation.values())
    assert reserve >= 0 and all(allocation[k] <= caps[k] for k in caps)
    return dict(sorted(allocation.items())), reserve


def example():
    # EUR cents; all organisations and evidence are invented.
    return [
        dict(id="A", eligible=True, cap=900_000_000, active=6000,
             activity=180000, retained=4200, priority_months=6000, quality=80),
        dict(id="B", eligible=True, cap=800_000_000, active=3000,
             activity=96000, retained=2100, priority_months=9000, quality=90),
        dict(id="C", eligible=True, cap=600_000_000, active=1000,
             activity=24000, retained=700, priority_months=5000, quality=70),
    ]


class AllocationTests(unittest.TestCase):
    def test_conserves_and_respects_cap(self):
        a, reserve = allocate(2_000_000_000, example())
        self.assertEqual(sum(a.values()) + reserve, 2_000_000_000)
        self.assertEqual(a["A"], 900_000_000)
        self.assertEqual(reserve, 0)
        self.assertTrue(all(a[r["id"]] <= r["cap"] for r in example()))

    def test_all_ineligible_and_empty(self):
        rows = [dict(row, eligible=False) for row in example()]
        self.assertEqual(allocate(100, rows), ({"A": 0, "B": 0, "C": 0}, 100))
        self.assertEqual(allocate(100, []), ({}, 100))

    def test_zero_metric_reserve(self):
        rows = [dict(row, priority_months=0) for row in example()]
        a, reserve = allocate(100, rows)
        self.assertEqual(reserve, 15)
        self.assertEqual(sum(a.values()), 85)

    def test_caps_exhausted(self):
        a, reserve = allocate(100, [dict(r, cap=10) for r in example()])
        self.assertEqual(a, {"A": 10, "B": 10, "C": 10})
        self.assertEqual(reserve, 70)

    def test_order_independent(self):
        self.assertEqual(allocate(101, example()),
                         allocate(101, list(reversed(example()))))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            allocate(-1, example())
        with self.assertRaises(ValueError):
            allocate(100, [example()[0], example()[0]])
        with self.assertRaises(ValueError):
            allocate(100, [dict(example()[0], activity=-1)])
        with self.assertRaises(ValueError):
            allocate(100, [dict(example()[0], retained=6001)])
        with self.assertRaises(ValueError):
            allocate(100, example(), dict(WEIGHTS, base=11))
        with self.assertRaises(KeyError):
            allocate(100, [{"id": "A", "eligible": True, "cap": 50}])

    def test_single_eligible(self):
        rows = [example()[0], dict(example()[1], eligible=False)]
        self.assertEqual(allocate(100, rows), ({"A": 100, "B": 0}, 0))

    def test_rounding_tie(self):
        rows = [dict(example()[0], id=k, cap=100) for k in ("B", "A")]
        self.assertEqual(allocate(1, rows), ({"A": 1, "B": 0}, 0))


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        unittest.main(argv=[sys.argv[0]])
    else:
        result, remainder = allocate(2_000_000_000, example())
        for k, v in result.items():
            print(f"{k}: EUR {v // 100:,}.{v % 100:02d}")
        print(f"reserve: EUR {remainder // 100:,}.{remainder % 100:02d}")
