import unittest
from datetime import date

import app


class B3ExpiryCalendarTests(unittest.TestCase):
    def test_expiry_count_excludes_operation_day_and_includes_expiry(self):
        # DOL January/27: expiry on the first B3 session after New Year.
        self.assertEqual(app.calcular_dias_di(date(2026, 12, 23), "2027-01-04"), 4)

    def test_b3_closure_days_are_excluded(self):
        self.assertFalse(app.dia_util_b3(date(2026, 12, 24)))
        self.assertFalse(app.dia_util_b3(date(2026, 12, 31)))
        self.assertTrue(app.dia_util_b3(date(2026, 7, 9)))

    def test_missing_or_invalid_expiry_does_not_guess(self):
        self.assertIsNone(app.calcular_dias_di(date(2026, 12, 11), None))
        self.assertIsNone(app.calcular_dias_di(date(2026, 12, 11), "invalid"))
        self.assertIsNone(app.calcular_dias_di(date(2027, 1, 5), "2027-01-04"))


if __name__ == "__main__":
    unittest.main()
