"""CSV / JSON export of a quote result (in-memory strings, nothing saved)."""
from __future__ import annotations

import csv
import io
import json

COLUMNS = [
    ("label", "색"), ("yarn", "원사"), ("work_strands", "작업 합사"), ("effective_m_per_g", "유효 m/g"),
    ("stitches", "코 수"), ("stitch_share_pct", "코 비율(%)"), ("length_share_pct", "실 길이 비율(%)"),
    ("base_length_m", "기본 길이(m)"), ("final_length_m", "여유 포함 길이(m)"), ("mass_g", "중량(g)"),
    ("cone_weight_g", "콘 중량(g)"), ("cones_needed", "필요 콘 수"), ("pieces_per_cone", "1콘당 장수"),
]


def to_csv(q: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([h for _, h in COLUMNS])
    for c in q["colors"]:
        w.writerow([c.get(k) for k, _ in COLUMNS])
    t = q["total"]
    w.writerow(["합계", "", "", "", q["inputs"]["total_stitches"], 100.0, 100.0, "",
                f'{t["final_length_m"]:.2f}', f'{t["mass_g"]:.1f}', "", "", ""])
    for msg in q["warnings"]:
        w.writerow(["경고", msg] + [""] * (len(COLUMNS) - 2))
    return buf.getvalue()


def to_json(q: dict) -> str:
    return json.dumps(q, ensure_ascii=False, indent=2, sort_keys=True, default=str)


def attach_exports(q: dict) -> dict:
    q = dict(q)
    q["export_csv"] = to_csv(q)
    q["export_json"] = to_json(q)
    return q


# ---------------------------------------------------------------- compact
def compact_quote(q: dict) -> dict:
    """Numbers only — what the LLM needs to write the answer. ~1/3 the size of the full result."""
    i = q["inputs"]
    out = {
        "mode": q["mode"],
        "stitch_w_mm": i["stitch_width_mm"], "course_len_mm": i["course_length_mm"],
        "course_len_from": "swatch" if i["course_length_method"] == "swatch" else "k_loop_4.2",
        "wales": i["wales"], "courses": i["courses"], "stitches": i["total_stitches"],
        "colors": [],
        "total_m": q["total"]["final_length_m"], "total_g": q["total"]["mass_g"],
        "single_color_g": q["single_color_comparison_g"],
        "single_color_with_waste_g": q["single_color_comparison_with_waste_g"],
        "warnings": q["warnings"],
    }
    for c in q["colors"]:
        row = {"label": c["label"], "yarn": c["yarn"], "strands": c["work_strands"], "m_per_g": c["effective_m_per_g"],
               "stitch_pct": c["stitch_share_pct"], "length_pct": c["length_share_pct"],
               "base_m": c["base_length_m"], "m": c["final_length_m"], "g": c["mass_g"],
               "cone_g": c["cone_weight_g"], "cones": c["cones_needed"], "pieces_per_cone": c["pieces_per_cone"]}
        if c.get("winding_guide"):
            row["wind_each_m"] = c["winding_guide"]["per_strand_length_m"]
            row["wind_each_g"] = c["winding_guide"]["per_strand_mass_g"]
        out["colors"].append(row)
    return out


def compact_grid(s: dict) -> dict:
    return {"wales": s["wales"], "courses": s["courses"], "stitches": s["total_stitches"],
            "bg": s["color_counts"][0], "fg": s["color_counts"][1],
            "bg_pct": round(100 * s["color_ratios"][0], 1), "fg_pct": round(100 * s["color_ratios"][1], 1),
            "max_float": max(s["max_float"].values()), "over_5_float_spans": s["over_5_float_spans"]}


def dumps_compact(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))
