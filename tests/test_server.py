"""MCP tool layer: compact outputs, file-path input, export on demand."""
import json

import server
from tests.test_scenarios import DEMO_CSV


def j(s):
    return json.loads(s)


Y2 = {"count_notation": "2/24수", "work_strands": 2, "cone_weight_g": 100}


def test_quote_compact_matches_scenario1():
    d = j(server.tool_quote(Y2, Y2, width_cm=60, height_cm=90, wales_per_10cm=26, courses_per_10cm=35,
                            ratio_bg=78, ratio_fg=22))
    assert d["ok"] and (d["total_m"], d["total_g"]) == (1101.87, 183.6)
    assert d["colors"][1]["length_pct"] == 33.6
    assert "export_csv" not in d


def test_quote_compact_is_small():
    s = server.tool_quote(Y2, Y2, width_cm=60, height_cm=90, wales_per_10cm=26, courses_per_10cm=35,
                          ratio_bg=78, ratio_fg=22)
    assert len(s) < 1200


def test_parse_grid_by_path_then_quote():
    g = j(server.tool_parse_grid(file_path=str(DEMO_CSV)))
    assert (g["wales"], g["courses"], g["max_float"]) == (74, 111, 74)
    y = {"count_notation": "2/15수"}
    d = j(server.tool_quote(y, y, stitch_width_mm=4.5, bg=6090, fg=2124,
                            max_float=g["max_float"], over_5_float_spans=g["over_5_float_spans"]))
    assert (d["total_m"], d["total_g"], d["single_color_g"]) == (215.50, 28.7, 20.7)
    assert any("74코" in w for w in d["warnings"])


def test_exports_on_request():
    y = {"count_notation": "2/15수"}
    assert server.tool_quote(y, y, stitch_width_mm=4.5, bg=6090, fg=2124, output="csv").startswith("색,원사")
    assert j(server.tool_quote(y, y, stitch_width_mm=4.5, bg=6090, fg=2124, output="json"))["total"]["mass_g"] == 28.7


def test_errors_are_compact():
    d = j(server.tool_parse_grid(file_path="nope.csv"))
    assert d["ok"] is False and "찾을 수 없습니다" in d["error"]
