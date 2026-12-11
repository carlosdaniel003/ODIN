import unittest
from datetime import datetime
from src.core.f2_shift_counter import F2ShiftCounter


class ShiftCounterTests(unittest.TestCase):
    def test_boundaries_and_midnight_with_custom_third_shift(self):
        counter = F2ShiftCounter(("06:45", "16:33", "23:45"))
        for hour, minute, shift in [(6,44,3),(6,45,1),(16,32,1),(16,33,2),(23,44,2),(23,45,3)]:
            now = datetime(2026,12,11,hour,minute)
            self.assertEqual(shift,counter.shift_at(now)[1])
        before = datetime(2026,12,11,23,59)
        after = datetime(2026,12,12,0,0)
        counter.record("OK",before,before)
        counter.advance(after)
        self.assertEqual((1,1,0),counter.totals)
        start = datetime(2026,12,12,6,45)
        counter.advance(start)
        counter.record("NG",before,start)
        self.assertEqual((0,0,0),counter.totals)
        counter.record("NG",start,start)
        self.assertEqual((1,0,1),counter.totals)

    def test_restore_from_retained_records_across_midnight(self):
        counter = F2ShiftCounter(("06:45", "16:33", "23:45"))
        records = [
            {"data":"11/12/2026","hora":"23:44:59","status":"NG"},
            {"data":"11/12/2026","hora":"23:45:00","status":"OK"},
            {"data":"12/12/2026","hora":"00:01:00","status":"NG"},
            {"data":"12/12/2026","hora":"08:00:00","status":"OK"},
        ]
        counter.restore(records, datetime(2026,12,12,0,5))
        self.assertEqual((2,1,1),counter.totals)
