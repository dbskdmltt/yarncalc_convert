"""YarnCalc FairIsle — deterministic calculation engine (pure functions).

All numbers are computed here, never by the LLM.
Rounding policy (matches the proposal's tables):
  * Intermediate values stay full-precision floats.
  * Per-color outputs are rounded once at the end: length 0.01 m, mass 0.1 g.
  * Totals are the SUM OF THE DISPLAYED per-color values, so a table always adds up
    (e.g. 138.18 + 77.32 = 215.50, 34.5 + 19.3 = 53.8).
  * Cones / pieces-per-cone use the unrounded mass.
  * Python's round() (round-half-to-even) is used everywhere for reproducibility.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, asdict
from typing import Optional

NE_TO_NM = 1.6934
DEFAULT_K_LOOP = 4.2
DEFAULT_F_FLOAT = 1.10
DEFAULT_WASTE = 0.10
FLOAT_WARN_LIMIT = 5
SWATCH_DEFAULT_NOTE = "스와치 미입력 — 관행 기본 계수(4.2)로 추정"


class YarnCalcError(ValueError):
    """Input outside the supported range (message is user-facing Korean)."""


# ---------------------------------------------------------------- 1. yarn count
_SUPPLIER = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(수|nm|ne)?\s*$", re.I)
_SINGLE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(nm|ne|tex|m/g|m_per_g|수)?\s*$", re.I)


def _norm_unit(u: Optional[str]) -> Optional[str]:
    if u is None:
        return None
    u = u.strip().lower()
    return {"nm": "Nm", "수": "Nm", "ne": "Ne", "tex": "tex", "m/g": "m_per_g", "m_per_g": "m_per_g"}.get(u)


def _to_nm(value: float, unit: str) -> float:
    if value <= 0:
        raise YarnCalcError("번수 값은 0보다 커야 합니다.")
    if unit == "Nm" or unit == "m_per_g":
        return value
    if unit == "Ne":
        return NE_TO_NM * value
    if unit == "tex":  # tex = g / 1000 m  ->  m/g = 1000 / tex
        return 1000.0 / value
    raise YarnCalcError(f"지원하지 않는 단위입니다: {unit}")


def parse_count(count_notation: str, unit: Optional[str] = None) -> dict:
    """Parse a supplier count string into finished-yarn Nm (m/g).

    "2/24수" -> 24 / 2 = 12 m/g.  "16Nm" -> 16.  "30tex" -> 33.33.  "7.5m/g" -> 7.5.
    `unit` overrides the unit for the a/b form (e.g. "2/40" with unit="Ne").
    """
    s = str(count_notation).strip()
    m = _SUPPLIER.match(s)
    if m:
        plies, single = float(m.group(1)), float(m.group(2))
        if plies < 1:
            raise YarnCalcError("공급사 합수(a)는 1 이상이어야 합니다.")
        u = _norm_unit(unit) or _norm_unit(m.group(3)) or "Nm"
        if u in ("tex", "m_per_g"):
            raise YarnCalcError("a/b 표기는 Nm 또는 Ne 단위로만 해석합니다.")
        nm = _to_nm(single, u) / plies
        return {"supplier_plies": int(plies) if plies.is_integer() else plies,
                "single_count": single, "unit": u, "nm_finished": nm}
    m = _SINGLE.match(s)
    if m:
        u = _norm_unit(unit) or _norm_unit(m.group(2)) or "Nm"
        return {"supplier_plies": 1, "single_count": float(m.group(1)), "unit": u,
                "nm_finished": _to_nm(float(m.group(1)), u)}
    raise YarnCalcError(f"번수 표기를 해석할 수 없습니다: '{count_notation}' (예: 2/24수, 16Nm, 30tex, 7.5m/g)")


def convert(count_notation: str, unit: Optional[str] = None, work_strands: int = 1,
            required_length_m: Optional[float] = None) -> dict:
    """Tool 1 — yarncalc.convert."""
    if int(work_strands) != work_strands or work_strands < 1:
        raise YarnCalcError("작업 합사(work_strands)는 1 이상의 정수여야 합니다.")
    work_strands = int(work_strands)
    p = parse_count(count_notation, unit)
    eff = p["nm_finished"] / work_strands
    out = {
        "count_notation": count_notation,
        "unit": p["unit"],
        "supplier_plies": p["supplier_plies"],
        "nm_finished": round(p["nm_finished"], 4),
        "work_strands": work_strands,
        "effective_m_per_g": round(eff, 4),
        "winding_guide": winding_guide(work_strands, required_length_m, p["nm_finished"]),
    }
    return out


def winding_guide(work_strands: int, required_length_m: Optional[float], nm_finished: float) -> Optional[dict]:
    """Split-winding guide for multi-strand work. required_length_m = knitting length (strands held together)."""
    if work_strands < 2:
        return None
    guide = {
        "text": f"{work_strands}합 작업: 같은 실을 {work_strands}개 콘(또는 공 {work_strands}개)으로 나눠 감아 "
                f"함께 급사합니다.",
    }
    if required_length_m is not None:
        per = required_length_m  # each strand runs the full knitting length
        guide.update({
            "knitting_length_m": round(required_length_m, 2),
            "per_strand_length_m": round(per, 2),
            "per_strand_mass_g": round(per / nm_finished, 1),
            "total_yarn_length_m": round(per * work_strands, 2),
        })
        guide["text"] += (f" 편성 길이 {required_length_m:.2f} m 기준, 가닥마다 {per:.2f} m"
                          f"(약 {per / nm_finished:.1f} g)씩 {work_strands}개로 와인딩하세요.")
    return guide


@dataclass
class YarnSpec:
    count_notation: str
    work_strands: int = 1
    unit: Optional[str] = None
    cone_weight_g: float = 100.0
    c_twist: float = 1.00
    c_tension: float = 1.00

    @property
    def effective_m_per_g(self) -> float:
        return parse_count(self.count_notation, self.unit)["nm_finished"] / self.work_strands

    @property
    def nm_finished(self) -> float:
        return parse_count(self.count_notation, self.unit)["nm_finished"]

    @classmethod
    def from_any(cls, v) -> "YarnSpec":
        if isinstance(v, YarnSpec):
            return v
        if isinstance(v, str):
            return cls(count_notation=v)
        return cls(**{k: v[k] for k in v if k in cls.__dataclass_fields__})


# --------------------------------------------------------------- 2. course length
def stitch_width_mm(wales_per_10cm: float) -> float:
    if wales_per_10cm <= 0:
        raise YarnCalcError("게이지(10cm당 코 수)는 0보다 커야 합니다.")
    return 100.0 / wales_per_10cm


def course_length_mm(stitch_w_mm: float, eff_m_per_g: float, swatch: Optional[dict] = None,
                     k_loop: float = DEFAULT_K_LOOP) -> tuple[float, str, Optional[str]]:
    """Returns (ℓ mm/stitch, method, note). Swatch = single-color swatch {mass_g, wales, courses}."""
    if swatch and swatch.get("mass_g"):
        n = swatch["wales"] * swatch["courses"]
        if n <= 0:
            raise YarnCalcError("스와치 코·단 수는 0보다 커야 합니다.")
        return swatch["mass_g"] * eff_m_per_g * 1000.0 / n, "swatch", None
    return k_loop * stitch_w_mm, "default_k_loop", SWATCH_DEFAULT_NOTE


# ----------------------------------------------------------------------- 3. quote
@dataclass
class Correction:
    f_float: float = DEFAULT_F_FLOAT
    c_twist: Optional[float] = None    # overrides per-yarn value when given
    c_tension: Optional[float] = None
    waste: float = DEFAULT_WASTE
    k_loop: float = DEFAULT_K_LOOP


def quote(*, yarn_bg, yarn_fg, wales: Optional[int] = None, courses: Optional[int] = None,
          width_cm: Optional[float] = None, height_cm: Optional[float] = None,
          wales_per_10cm: Optional[float] = None, courses_per_10cm: Optional[float] = None,
          stitch_width_mm_: Optional[float] = None,
          ratio_bg: Optional[float] = None, ratio_fg: Optional[float] = None,
          stitch_counts: Optional[dict] = None, grid_stats: Optional[dict] = None,
          swatch: Optional[dict] = None, correction: Optional[dict] = None,
          labels: tuple[str, str] = ("배경", "포인트")) -> dict:
    """Tool 3 — yarncalc.quote.

    Mode A: (width_cm, height_cm, gauge) or (wales, courses) + ratio_bg/ratio_fg.
    Mode B: stitch_counts {bg, fg} (from parse_grid) + optional grid_stats (max_float, over_5_float_spans).
    Stitch width comes from wales_per_10cm or stitch_width_mm_ directly.
    """
    yb, yf = YarnSpec.from_any(yarn_bg), YarnSpec.from_any(yarn_fg)
    c = Correction(**(correction or {}))
    warnings: list[str] = []
    assumptions: list[str] = []

    # stitch width
    if stitch_width_mm_ is not None:
        w = float(stitch_width_mm_)
    elif wales_per_10cm is not None:
        w = stitch_width_mm(wales_per_10cm)
    else:
        raise YarnCalcError("게이지가 필요합니다: 10cm당 코 수(wales_per_10cm) 또는 코 폭(mm).")

    # stitch counts
    if stitch_counts:
        n_bg, n_fg = float(stitch_counts["bg"]), float(stitch_counts["fg"])
        mode = "grid"
    else:
        if wales is None or courses is None:
            if None in (width_cm, height_cm, wales_per_10cm, courses_per_10cm):
                raise YarnCalcError("치수(가로·세로 cm)와 게이지(10cm당 코·단) 또는 코×단 수가 필요합니다.")
            wales = round(width_cm * wales_per_10cm / 10.0)
            courses = round(height_cm * courses_per_10cm / 10.0)
        if ratio_bg is None and ratio_fg is None:
            raise YarnCalcError("배경/포인트 비율이 필요합니다 (예: 78 / 22).")
        rb = ratio_bg if ratio_bg is not None else (100 - ratio_fg if ratio_fg > 1 else 1 - ratio_fg)
        rf = ratio_fg if ratio_fg is not None else (100 - rb if rb > 1 else 1 - rb)
        tot_r = rb + rf
        if tot_r <= 0:
            raise YarnCalcError("비율 합이 0입니다.")
        total = wales * courses
        n_bg, n_fg = total * rb / tot_r, total * rf / tot_r
        mode = "ratio"
    n_total = n_bg + n_fg

    # course length (swatch uses the background yarn's effective m/g)
    ell, ell_method, note = course_length_mm(w, yb.effective_m_per_g, swatch, c.k_loop)
    if note:
        assumptions.append(note)

    def color(n_self, n_other, y: YarnSpec, label):
        base_mm = n_self * ell + n_other * w * c.f_float
        base_m = base_mm / 1000.0
        twist = c.c_twist if c.c_twist is not None else y.c_twist
        tension = c.c_tension if c.c_tension is not None else y.c_tension
        final_m = base_m * twist * tension * (1 + c.waste)
        eff = y.effective_m_per_g
        mass = final_m / eff
        return {
            "label": label,
            "yarn": y.count_notation,
            "work_strands": y.work_strands,
            "effective_m_per_g": round(eff, 4),
            "stitches": int(round(n_self)) if float(n_self).is_integer() else round(n_self, 1),
            "stitch_share_pct": round(100 * n_self / n_total, 1),
            "base_length_m": round(base_m, 2),
            "final_length_m": round(final_m, 2),
            "mass_g": round(mass, 1),
            "cone_weight_g": y.cone_weight_g,
            "cones_needed": math.ceil(mass / y.cone_weight_g - 1e-12),
            "pieces_per_cone": math.floor(y.cone_weight_g / mass + 1e-12) if mass > 0 else None,
            "_final_m": final_m, "_mass": mass, "_base_m": base_m, "_eff": eff, "_y": y,
        }

    bg = color(n_bg, n_fg, yb, labels[0])
    fg = color(n_fg, n_bg, yf, labels[1])
    tot_final = bg["_final_m"] + fg["_final_m"]
    for col in (bg, fg):
        col["length_share_pct"] = round(100 * col["_final_m"] / tot_final, 1)
        y = col["_y"]
        col["winding_guide"] = winding_guide(y.work_strands, col["final_length_m"], y.nm_finished)

    # single-color comparison: same fabric knit in one color (background yarn), no floats.
    single_base_m = n_total * ell / 1000.0
    single_final_m = single_base_m * (c.c_twist or yb.c_twist) * (c.c_tension or yb.c_tension) * (1 + c.waste)

    # warnings
    stats = grid_stats or {}
    if stats.get("max_float"):
        mf = max(int(v) for v in stats["max_float"].values())
        if mf > FLOAT_WARN_LIMIT:
            warnings.append(f"최대 플로트 {mf}코, 5코 초과 구간 {stats.get('over_5_float_spans', 0)}개 — 중간 엮기 필요")
    if mode == "ratio":
        warnings.append("비율 모드: 플로트 미계산 (도안 넣으면 확인 가능)")
    for col in (bg, fg):
        if col["pieces_per_cone"] == 0:
            warnings.append(f"{col['label']}: 1장에 콘 {col['cone_weight_g']:g} g 초과 → {col['cones_needed']}콘 필요")
    warnings.extend(assumptions)

    total_len = round(bg["final_length_m"] + fg["final_length_m"], 2)
    total_mass = round(bg["mass_g"] + fg["mass_g"], 1)
    colors = [{k: v for k, v in col.items() if not k.startswith("_")} for col in (bg, fg)]

    result = {
        "mode": mode,
        "inputs": {
            "stitch_width_mm": round(w, 4),
            "course_length_mm": round(ell, 4),
            "course_length_method": ell_method,
            "wales": wales, "courses": courses,
            "total_stitches": int(round(n_total)),
            "correction": asdict(c),
        },
        "colors": colors,
        "total": {"final_length_m": total_len, "mass_g": total_mass},
        "single_color_comparison_g": round(single_base_m / yb.effective_m_per_g, 1),
        "single_color_comparison_with_waste_g": round(single_final_m / yb.effective_m_per_g, 1),
        "single_color_note": "single_color_comparison_g = 동일 코 수를 배경 실 단색으로 뜰 때의 순소요(여유·플로트 없음). "
                             "여유율까지 같은 조건으로 비교하려면 single_color_comparison_with_waste_g를 보세요.",
        "grid_stats": stats or None,
        "warnings": warnings,
        "assumptions": assumptions,
    }
    return result
