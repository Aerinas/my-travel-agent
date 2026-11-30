import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from travel_agent import TravelAgent
from travel_agent.tools.train import search_trains
from user_tools import get_tools


class TrainToolTests(unittest.TestCase):
    def test_city_query_returns_typed_sorted_demo_results(self):
        result = search_trains("上海", "杭州", "2026-12-10")
        self.assertTrue(result["is_demo"])
        self.assertEqual(result["source"], "local_csv_demo")
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["available_count"], 2)
        self.assertEqual([train["departure_time"] for train in result["trains"]], ["08:00", "10:00", "14:00"])
        self.assertEqual(result["trains"][0]["price"], 73.0)
        self.assertIsInstance(result["trains"][0]["remaining_tickets"], int)
        self.assertIn("演示", result["notice"])
        json.dumps(result, allow_nan=False)

    def test_station_filter_and_suffixes(self):
        result = search_trains(" 上海虹桥站 ", "杭州东站", "2026-12-10")
        self.assertEqual(result["count"], 2)
        self.assertEqual(search_trains("上海市", "杭州市", "2026-12-10")["count"], 3)
        self.assertEqual(search_trains("上海虹", "杭州", "2026-12-10")["count"], 0)

    def test_date_route_and_direction_are_respected(self):
        self.assertEqual(search_trains("上海", "杭州", "2026-12-11")["count"], 1)
        result = search_trains("上海", "南京", "2026-12-10")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["trains"][0]["destination_station"], "南京南")
        self.assertEqual(search_trains("杭州", "上海", "2026-12-10")["count"], 0)

    def test_sold_out_is_not_available(self):
        train = search_trains("上海", "杭州", "2026-12-10")["trains"][1]
        self.assertEqual(train["remaining_tickets"], 0)
        self.assertFalse(train["available"])

    def test_no_match_is_a_successful_query_with_empty_results(self):
        result = search_trains("北京", "杭州", "2026-12-10")
        self.assertEqual(result["status"], "no_results")
        self.assertEqual(result["trains"], [])
        self.assertEqual(result["available_count"], 0)
        self.assertIn("不代表", result["message"])

    def test_invalid_arguments_are_rejected(self):
        for date in ("明天", "2026-02-30", "20261210", "2026-12-1", None, 20261210):
            with self.subTest(date=date), self.assertRaises(ValueError):
                search_trains("上海", "杭州", date)
        for origin, destination in [(" ", "杭州"), (None, "杭州"), ("上海", 1)]:
            with self.subTest(origin=origin, destination=destination), self.assertRaises(ValueError):
                search_trains(origin, destination, "2026-12-10")

    def test_table_is_read_again_and_malformed_values_rejected(self):
        from travel_agent.tools import train as train_module

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trains.csv"
            with train_module._TABLE_PATH.open(encoding="utf-8", newline="") as source:
                reader = csv.DictReader(source)
                columns = reader.fieldnames
                row = next(reader)

            def write_row(price):
                row["price"] = price
                with path.open("w", encoding="utf-8", newline="") as target:
                    writer = csv.DictWriter(target, fieldnames=columns)
                    writer.writeheader()
                    writer.writerow(row)

            with patch.object(train_module, "_TABLE_PATH", path):
                write_row("88.50")
                self.assertEqual(search_trains("上海", "杭州", "2026-12-10")["trains"][0]["price"], 88.5)
                write_row("89.50")
                self.assertEqual(search_trains("上海", "杭州", "2026-12-10")["trains"][0]["price"], 89.5)
                for price in ("NaN", "-1", "bad"):
                    write_row(price)
                    with self.assertRaisesRegex(ValueError, "第 2 行配置错误"):
                        search_trains("上海", "杭州", "2026-12-10")
                path.write_text("wrong,columns\na,b\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "列名"):
                    search_trains("上海", "杭州", "2026-12-10")

    def test_registered_tool_executes_and_result_reaches_next_model_call(self):
        model = Mock(side_effect=[
            {"departure": "上海", "destination": "杭州", "days": 1, "start_date": "2026-12-10"},
            {"type": "tool_call", "name": "search_trains", "arguments": {
                "origin": "上海", "destination": "杭州", "date": "2026-12-10",
            }},
            {"type": "final", "itinerary": [{"day": 1, "activities": ["游览西湖"]}],
             "summary": "演示票价73元，有20张余票。", "assumptions": ["全部为演示数据"]},
        ])
        result = TravelAgent(model, get_tools()).run("2026-12-10从上海去杭州一天，请先查询火车。")
        self.assertEqual(result.status, "completed")
        self.assertTrue(result.tool_calls[0]["ok"])
        observation = json.loads(model.call_args_list[-1].args[0][-1]["content"])["tool_result"]
        self.assertEqual(observation["result"]["count"], 3)
        self.assertTrue(observation["result"]["is_demo"])


if __name__ == "__main__":
    unittest.main()
