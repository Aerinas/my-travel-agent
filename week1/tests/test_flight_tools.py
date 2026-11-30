import unittest
from travel_agent.tools.flight import search_flights

class FlightTests(unittest.TestCase):
    def test_demo_results_soldout_and_cross_day(self):
        result = search_flights("上海", "北京", "2026-12-10")
        self.assertTrue(result["is_demo"])
        self.assertEqual(result["count"], 4)
        self.assertEqual(result["available_count"], 3)
        self.assertEqual(result["flights"][-1]["arrival_datetime"], "2026-12-11T01:30")
        self.assertFalse(result["flights"][0]["available"])

    def test_filter_and_invalid_date(self):
        self.assertEqual(search_flights("上海虹桥机场", "北京首都机场", "2026-12-10")["count"], 2)
        self.assertEqual(search_flights("北京", "上海", "2026-12-10")["flights"], [])
        with self.assertRaises(ValueError):
            search_flights("上海", "北京", "明天")
