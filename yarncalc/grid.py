"""yarncalc.parse_grid — 2-color chart extraction from CSV or image (stateless)."""
from __future__ import annotations

import csv
import io
import re
from typing import Optional

import numpy as np

from .engine import YarnCalcError, FLOAT_WARN_LIMIT

UNSUPPORTED_MSG = ("현재 버전은 2색 페어아일 견적 전용입니다. 도안에서 {n}가지 값이 발견되었습니다 ({vals}). "
                   "3색 이상·인타샤는 지원 범위 밖입니다.")


# -------------------------------------------------------------------- CSV
def _read_csv(csv_content: str) -> list[list[str]]:
    text = csv_content.lstrip("﻿").strip()
    if not text:
        raise YarnCalcError("CSV 내용이 비어 있습니다.")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    sample = lines[0]
    if "," in sample or ";" in sample or "\t" in sample:
        delim = "," if "," in sample else (";" if ";" in sample else "\t")
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)]
        rows = [[c for c in r if c != ""] for r in rows]
    elif re.search(r"\s", sample.strip()):
        rows = [ln.split() for ln in lines]
    else:  # compact rows like "0011100"
        rows = [list(ln.strip()) for ln in lines]
    widths = {len(r) for r in rows}
    if len(widths) != 1:
        raise YarnCalcError(f"행마다 코 수가 다릅니다 (발견된 폭: {sorted(widths)}). 직사각형 격자만 지원합니다.")
    return rows


def grid_from_csv(csv_content: str, bg_value="0", fg_value="1") -> np.ndarray:
    rows = _read_csv(csv_content)
    vals = sorted({c for r in rows for c in r})
    bg_s, fg_s = str(bg_value), str(fg_value)
    if len(vals) > 2:
        raise YarnCalcError(UNSUPPORTED_MSG.format(n=len(vals), vals=", ".join(vals[:8])))
    unknown = [v for v in vals if v not in (bg_s, fg_s)]
    if unknown:
        raise YarnCalcError(f"배경/포인트 값({bg_s}/{fg_s})이 아닌 값이 있습니다: {unknown}. bg_value/fg_value를 지정하세요.")
    return np.array([[1 if c == fg_s else 0 for c in r] for r in rows], dtype=np.uint8)


# ------------------------------------------------------------------ image
def grid_from_image(image_bytes: bytes, target_wales: Optional[int] = None,
                    target_courses: Optional[int] = None, invert: bool = False) -> np.ndarray:
    import cv2

    buf = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        raise YarnCalcError("이미지를 읽을 수 없습니다 (PNG/JPG 지원).")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    thr, binary = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)  # dark -> 1

    h, w = binary.shape
    tw, tc = target_wales or w, target_courses or h
    # sample at cell centers (grid lines between cells are ignored)
    xs = ((np.arange(tw) + 0.5) * w / tw).astype(int).clip(0, w - 1)
    ys = ((np.arange(tc) + 0.5) * h / tc).astype(int).clip(0, h - 1)
    g = binary[np.ix_(ys, xs)].astype(np.uint8)

    # 3-color guard on the sampled cells only: cells far from both class mean colors
    px = img[np.ix_(ys, xs)].reshape(-1, 3).astype(np.float32)
    lab = g.reshape(-1)
    if lab.min() != lab.max():
        means = np.stack([px[lab == k].mean(0) for k in (0, 1)])
        d = np.min(np.linalg.norm(px[:, None, :] - means[None], axis=2), axis=1)
        if (d > 60).mean() > 0.05:
            raise YarnCalcError("이미지에서 3가지 이상 색이 감지되었습니다. 현재 버전은 2색 페어아일 전용입니다.")
    return 1 - g if invert else g


# ------------------------------------------------------------------ stats
def row_runs(row: np.ndarray) -> list[tuple[int, int]]:
    """[(color, run_length), ...] for one course."""
    out, start = [], 0
    for i in range(1, len(row) + 1):
        if i == len(row) or row[i] != row[start]:
            out.append((int(row[start]), i - start))
            start = i
    return out


def grid_stats(g: np.ndarray, bg_value="0", fg_value="1") -> dict:
    courses, wales = g.shape
    n1 = int(g.sum())
    n0 = int(g.size - n1)
    # a run of color X of length L  ==  color Y floats L stitches behind it
    max_float = {0: 0, 1: 0}
    over = 0
    over_by_color = {0: 0, 1: 0}
    float_spans = {0: [], 1: []}  # spans of the floating yarn
    for r in g:
        for color, L in row_runs(r):
            floating = 1 - color
            float_spans[floating].append(L)
            max_float[floating] = max(max_float[floating], L)
            if L > FLOAT_WARN_LIMIT:
                over += 1
                over_by_color[floating] += 1
    return {
        "wales": wales,
        "courses": courses,
        "total_stitches": int(g.size),
        "color_counts": {0: n0, 1: n1},
        "color_ratios": {0: round(n0 / g.size, 4), 1: round(n1 / g.size, 4)},
        "max_float": max_float,
        "over_5_float_spans": over,
        "over_5_float_spans_by_color": over_by_color,
        "value_map": {0: str(bg_value), 1: str(fg_value)},
        "preview_summary": (f"{wales}코 × {courses}단 = {g.size:,}코 · 배경(0) {n0:,}코 {100*n0/g.size:.1f}% · "
                            f"포인트(1) {n1:,}코 {100*n1/g.size:.1f}% · 최대 플로트 {max(max_float.values())}코 · "
                            f"5코 초과 구간 {over}개"),
        "_float_spans": float_spans,
    }


def parse_grid(csv_content: Optional[str] = None, image_bytes: Optional[bytes] = None,
               target_wales: Optional[int] = None, target_courses: Optional[int] = None,
               bg_value="0", fg_value="1", invert: bool = False) -> dict:
    """Tool 2 — yarncalc.parse_grid. Nothing is written to disk."""
    if (csv_content is None) == (image_bytes is None):
        raise YarnCalcError("csv_content 또는 image_bytes 중 하나만 넣어 주세요.")
    if csv_content is not None:
        g = grid_from_csv(csv_content, bg_value, fg_value)
        source = "csv"
    else:
        g = grid_from_image(image_bytes, target_wales, target_courses, invert)
        source = "image"
    s = grid_stats(g, bg_value, fg_value)
    s.pop("_float_spans")
    s["source"] = source
    s["stitch_counts"] = {"bg": s["color_counts"][0], "fg": s["color_counts"][1]}
    return s
