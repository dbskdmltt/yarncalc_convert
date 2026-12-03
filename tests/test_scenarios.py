"""Spec §5 — the three proposal scenarios must match to the last printed digit."""
import base64
import json
from pathlib import Path

import numpy as np
import pytest

from yarncalc import YarnCalcError, convert, parse_grid, quote, to_json, attach_exports

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_CSV = ROOT / "samples" / "sample-qr-v3-74x111.csv"
DEMO_CSV = ROOT / "samples" / "demo-qr-v3-74x111.csv"


# ------------------------------------------------------------------ convert
@pytest.mark.parametrize("notation,nm", [("2/16수", 8.0), ("2/24수", 12.0), ("2/15수", 7.5),
                                         ("16Nm", 16.0), ("7.5m/g", 7.5), ("50tex", 20.0)])
def test_count_parsing(notation, nm):
    assert convert(notation)["nm_finished"] == nm


def test_ne_and_work_strands():
    assert convert("30", unit="Ne")["nm_finished"] == round(30 * 1.6934, 4)
    assert convert("2/24수", work_strands=2)["effective_m_per_g"] == 6.0
    assert convert("2/24수", work_strands=3)["effective_m_per_g"] == 4.0


def test_winding_guide_splits_total_yarn():
    g = convert("2/24수", work_strands=2, required_length_m=731.39)["winding_guide"]
    assert g["per_strand_length_m"] == 731.39 and g["total_yarn_length_m"] == 1462.78


# --------------------------------------------------------------- scenario 1
def scenario1():
    y = {"count_notation": "2/24수", "work_strands": 2, "cone_weight_g": 100}
    return quote(yarn_bg=y, yarn_fg=y, width_cm=60, height_cm=90, wales_per_10cm=26, courses_per_10cm=35,
                 ratio_bg=78, ratio_fg=22, correction={"f_float": 1.10, "waste": 0.10})


def test_scenario1_ratio_mode():
    q = scenario1()
    assert (q["inputs"]["wales"], q["inputs"]["courses"]) == (156, 315)
    bg, fg = q["colors"]
    assert (bg["base_length_m"], bg["final_length_m"], bg["mass_g"], bg["cones_needed"]) == (664.90, 731.39, 121.9, 2)
    assert (fg["base_length_m"], fg["final_length_m"], fg["mass_g"], fg["cones_needed"]) == (336.80, 370.48, 61.7, 1)
    assert fg["stitch_share_pct"] == 22.0 and fg["length_share_pct"] == 33.6
    assert q["total"] == {"final_length_m": 1101.87, "mass_g": 183.6}
    assert "스와치 미입력 — 관행 기본 계수(4.2)로 추정" in q["warnings"]


# ------------------------------------------------------------ scenario 2/3
QR_COUNTS = {"bg": 8214 - 2124, "fg": 2124}


def grid_quote(count, strands):
    y = {"count_notation": count, "work_strands": strands, "cone_weight_g": 100}
    return quote(yarn_bg=y, yarn_fg=y, stitch_width_mm_=4.5, stitch_counts=QR_COUNTS)


def test_scenario2_grid_numbers():
    q = grid_quote("2/15수", 1)
    bg, fg = q["colors"]
    assert (bg["final_length_m"], bg["mass_g"], bg["cones_needed"], bg["pieces_per_cone"]) == (138.18, 18.4, 1, 5)
    assert (fg["final_length_m"], fg["mass_g"], fg["cones_needed"], fg["pieces_per_cone"]) == (77.32, 10.3, 1, 9)
    assert q["total"] == {"final_length_m": 215.50, "mass_g": 28.7}
    assert q["single_color_comparison_g"] == 22.8
    assert q["single_color_net_g"] == 20.7


@pytest.mark.skipif(not OFFICIAL_CSV.exists(), reason="samples/sample-qr-v3-74x111.csv 미업로드")
def test_scenario2_official_csv_stats():
    s = parse_grid(OFFICIAL_CSV.read_text(encoding="utf-8"))
    assert (s["wales"], s["courses"], s["total_stitches"]) == (74, 111, 8214)
    assert s["color_counts"][1] == 2124
    assert max(s["max_float"].values()) == 74
    assert s["over_5_float_spans"] == 255
    q = quote(yarn_bg="2/15수", yarn_fg="2/15수", stitch_width_mm_=4.5,
              stitch_counts=s["stitch_counts"], grid_stats=s)
    assert any("74코" in w and "255개" in w for w in q["warnings"])


def test_scenario3_yarn_change_and_determinism():
    base = grid_quote("2/15수", 1)
    runs = [grid_quote("2/24수", 3) for _ in range(3)]
    assert len({to_json(attach_exports(r)) for r in runs}) == 1  # byte-identical
    q = runs[0]
    assert q["total"]["final_length_m"] == base["total"]["final_length_m"] == 215.50
    assert q["total"]["mass_g"] == 53.8
    assert round(q["total"]["mass_g"] / base["total"]["mass_g"], 2) == 1.87
    assert q["colors"][0]["pieces_per_cone"] == 2


# -------------------------------------------------------------- parse_grid
def test_demo_qr_structure():
    s = parse_grid(DEMO_CSV.read_text())
    assert (s["wales"], s["courses"]) == (74, 111)
    assert s["max_float"][1] == 74  # quiet-zone rows: point yarn floats the full width


def test_float_runs_small():
    s = parse_grid("0,0,0,0,0,0,1\n1,1,0,1,1,1,1")
    assert s["max_float"] == {0: 4, 1: 6}
    assert s["over_5_float_spans"] == 1


def test_three_colors_rejected():
    with pytest.raises(YarnCalcError, match="2색"):
        parse_grid("0,1,2\n0,1,1")


def test_image_roundtrip():
    import cv2
    g = np.array([[0, 1, 1, 0], [1, 0, 0, 1], [0, 0, 1, 1]], dtype=np.uint8)
    img = np.kron(np.where(g == 1, 0, 255), np.ones((10, 10))).astype(np.uint8)
    ok, png = cv2.imencode(".png", img)
    s = parse_grid(image_bytes=png.tobytes(), target_wales=4, target_courses=3)
    assert s["color_counts"] == {0: 6, 1: 6} and s["source"] == "image"


def test_swatch_back_calculation():
    y = {"count_notation": "2/24수", "work_strands": 2}
    q = quote(yarn_bg=y, yarn_fg=y, wales=40, courses=40, wales_per_10cm=26, ratio_bg=78,
              swatch={"mass_g": 10.0, "wales": 40, "courses": 50})
    assert q["inputs"]["course_length_method"] == "swatch"
    assert q["inputs"]["course_length_mm"] == 30.0  # 10 g * 6 m/g * 1000 / 2000
    assert "스와치 미입력 — 관행 기본 계수(4.2)로 추정" not in q["warnings"]


def test_exports_parse():
    q = attach_exports(scenario1())
    assert json.loads(q["export_json"])["total"]["final_length_m"] == 1101.87
    assert q["export_csv"].splitlines()[0].startswith("색,원사")


DEMO_PNG = ROOT / "samples" / "demo-qr-v3-74x111.png"


def test_png_chart_with_grid_lines_matches_csv():
    a = parse_grid(DEMO_CSV.read_text())
    b = parse_grid(image_bytes=DEMO_PNG.read_bytes(), target_wales=74, target_courses=111)
    for k in ("wales", "courses", "color_counts", "max_float", "over_5_float_spans"):
        assert a[k] == b[k], k


def test_png_three_colors_rejected():
    import cv2
    img = np.zeros((30, 30, 3), np.uint8)
    img[:, :10] = (255, 255, 255); img[:, 10:20] = (0, 0, 255); img[:, 20:] = (0, 0, 0)
    ok, png = cv2.imencode(".png", img)
    with pytest.raises(YarnCalcError, match="3가지"):
        parse_grid(image_bytes=png.tobytes(), target_wales=3, target_courses=3)
