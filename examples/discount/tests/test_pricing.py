import unittest

from demo_pricing import safe_discount


class DiscountTests(unittest.TestCase):
    def test_regular_discount(self):
        self.assertEqual(safe_discount(100, 20), 80)

    def test_endpoints(self):
        self.assertEqual(safe_discount(100, 0), 100)
        self.assertEqual(safe_discount(100, 100), 0)

    def test_reject_negative_input(self):
        for price, pct in [(-1, 20), (100, -1)]:
            with self.subTest(price=price, pct=pct), self.assertRaises(ValueError):
                safe_discount(price, pct)

    def test_reject_over_100(self):
        with self.assertRaises(ValueError):
            safe_discount(100, 150)
