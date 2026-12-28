import unittest

from limit import clamp_percent


class LimitTests(unittest.TestCase):
    def test_common_inputs(self):
        for value, expected in [(-1, 0), (42, 42), (102, 100)]:
            self.assertEqual(clamp_percent(value), expected)
