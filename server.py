"""YarnCalc FairIsle — MCP server: yarncalc.convert / yarncalc.parse_grid / yarncalc.quote.

Token-saving design:
  * Chart files are passed by path or URL — the LLM never re-types the grid.
  * Results are compact one-line JSON, numbers only. Full result / CSV / JSON exports on request.

Run:  python server.py                     (stdio)
      python server.py --http --port 8000  (streamable-http, endpoint /mcp)
"""
from __future__ import annotations

import argparse
import base64
import ipaddress
import os
import socket
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import Field

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from yarncalc import (YarnCalcError, compact_grid, compact_quote, convert, dumps_compact, parse_grid, quote,
                      to_csv, to_json)

MAX_FILE_BYTES = 5 * 1024 * 1024
REMOTE = os.environ.get("YARNCALC_REMOTE") == "1"
# LLM function-name rules (OpenAI/Anthropic: ^[a-zA-Z0-9_-]{1,64}$) reject dots, so "_" is the safe default.
SEP = os.environ.get("YARNCALC_TOOL_SEP", "_")  # public deployment: no local file reads
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}

mcp = _Server(name="yarncalc", instructions="2색 페어아일 실 견적. 수치는 모두 이 도구로 계산한다.")


def _ok(d: dict) -> str:
    return dumps_compact({"ok": True, **d})


def _err(e: Exception) -> str:
    return dumps_compact({"ok": False, "error": str(e)})


def _check_public_url(url: str) -> None:
    """Block SSRF: only http(s) to public IPs (no localhost, private ranges, cloud metadata)."""
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise YarnCalcError("file_url은 http(s) 주소여야 합니다.")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror:
        raise YarnCalcError(f"주소를 찾을 수 없습니다: {u.hostname}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise YarnCalcError("내부 네트워크 주소는 불러올 수 없습니다.")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)


def _load(file_path: Optional[str], file_url: Optional[str]) -> tuple[bytes, bool]:
    """Read a chart into memory only (stateless). Returns (bytes, is_image)."""
    if file_path and REMOTE:
        raise YarnCalcError("원격 서버에서는 file_path를 쓸 수 없습니다. file_url 또는 csv_content를 넣어 주세요.")
    if file_path:
        p = Path(file_path)
        if not p.is_file():
            raise YarnCalcError(f"파일을 찾을 수 없습니다: {file_path}")
        if p.stat().st_size > MAX_FILE_BYTES:
            raise YarnCalcError("도안 파일은 5 MB 이하만 지원합니다.")
        return p.read_bytes(), p.suffix.lower() in IMAGE_EXT
    _check_public_url(file_url)
    with _opener.open(file_url, timeout=15) as r:
        data = r.read(MAX_FILE_BYTES + 1)
        ctype = r.headers.get("Content-Type", "")
    if len(data) > MAX_FILE_BYTES:
        raise YarnCalcError("도안 파일은 5 MB 이하만 지원합니다.")
    is_img = ctype.startswith("image/") or Path(file_url.split("?")[0]).suffix.lower() in IMAGE_EXT
    return data, is_img


@mcp.tool(name=f"yarncalc{SEP}convert", structured_output=False,
          description="번수(2/24수·16Nm·30tex·7.5m/g·Ne) → 완제품 Nm, 작업 합사 기준 유효 m/g, 와인딩 분할. "
                      "공급사 합수(2/24의 2)와 work_strands는 별개.")
def tool_convert(
    count_notation: str,
    work_strands: Annotated[int, Field(ge=1)] = 1,
    unit: Annotated[Optional[str], Field(description="Nm|Ne|tex|m_per_g, 생략 시 추론")] = None,
    required_length_m: Annotated[Optional[float], Field(description="편성 길이 m (와인딩 안내용)")] = None,
) -> str:
    try:
        r = convert(count_notation, unit, work_strands, required_length_m)
        g = r.pop("winding_guide")
        if g and "per_strand_length_m" in g:
            r.update(wind_each_m=g["per_strand_length_m"], wind_each_g=g["per_strand_mass_g"])
        return _ok(r)
    except YarnCalcError as e:
        return _err(e)


@mcp.tool(name=f"yarncalc{SEP}parse_grid", structured_output=False,
          description="2색 도안(CSV 0/1 격자 또는 이미지)에서 코×단, 색별 코 수, 최대 플로트, 5코 초과 플로트 구간 수 추출. "
                      "도안은 file_url(원격) 또는 file_path(로컬)로 넘긴다. 파일 주소가 없을 때만 csv_content.")
def tool_parse_grid(
    file_path: Optional[str] = None,
    file_url: Optional[str] = None,
    csv_content: Annotated[Optional[str], Field(description="작은 격자 전용")] = None,
    image_base64: Optional[str] = None,
    target_wales: Annotated[Optional[int], Field(description="이미지 리샘플링 코 수")] = None,
    target_courses: Annotated[Optional[int], Field(description="이미지 리샘플링 단 수")] = None,
    bg_value: str = "0",
    fg_value: str = "1",
    invert: Annotated[bool, Field(description="이미지에서 밝은 색을 포인트로")] = False,
) -> str:
    try:
        given = [x for x in (file_path, file_url, csv_content, image_base64) if x]
        if len(given) != 1:
            raise YarnCalcError("file_path, file_url, csv_content, image_base64 중 하나만 넣어 주세요.")
        if file_path or file_url:
            data, is_img = _load(file_path, file_url)
            csv_text, img = (None, data) if is_img else (data.decode("utf-8-sig"), None)
        else:
            csv_text, img = csv_content, (base64.b64decode(image_base64) if image_base64 else None)
        s = parse_grid(csv_text, img, target_wales, target_courses, bg_value, fg_value, invert)
        return _ok(compact_grid(s))
    except (YarnCalcError, ValueError, OSError) as e:
        return _err(e)


@mcp.tool(name=f"yarncalc{SEP}quote", structured_output=False,
          description="2색 페어아일 색별 m·g·콘 수·1콘당 장수, 코 비율 vs 실 길이 비율, 단색 비교, 경고. "
                      "실은 yarn(번수)·strands(작업 합사)·cone_g(콘 g). 포인트 실이 다르면 fg_yarn·fg_strands·fg_cone_g. "
                      "A: 치수+게이지+비율. B: parse_grid의 bg/fg/max_float/over_5_float_spans. 내려받기 요청 시에만 output=csv|json.")
def tool_quote(
    yarn: Annotated[str, Field(description='번수 표기. 예: "2/24수", "16Nm", "7.5m/g"')],
    strands: Annotated[int, Field(ge=1, description="작업 합사(편기에 함께 넣는 가닥 수)")] = 1,
    cone_g: Annotated[float, Field(gt=0, description="콘 1개 중량 g")] = 100,
    fg_yarn: Annotated[Optional[str], Field(description="포인트 실이 다를 때만")] = None,
    fg_strands: Optional[int] = None,
    fg_cone_g: Optional[float] = None,
    width_cm: Optional[float] = None,
    height_cm: Optional[float] = None,
    wales_per_10cm: Optional[float] = None,
    courses_per_10cm: Optional[float] = None,
    stitch_width_mm: Annotated[Optional[float], Field(description="코 폭 mm (wales_per_10cm 대신)")] = None,
    wales: Optional[int] = None,
    courses: Optional[int] = None,
    ratio_bg: Annotated[Optional[float], Field(description="배경 비율, 78 또는 0.78")] = None,
    ratio_fg: Optional[float] = None,
    bg: Annotated[Optional[int], Field(description="배경 코 수 (parse_grid)")] = None,
    fg: Annotated[Optional[int], Field(description="포인트 코 수 (parse_grid)")] = None,
    max_float: Optional[int] = None,
    over_5_float_spans: Optional[int] = None,
    swatch_mass_g: Annotated[Optional[float], Field(description="단색 스와치 무게 g")] = None,
    swatch_wales: Optional[int] = None,
    swatch_courses: Optional[int] = None,
    waste: Annotated[Optional[float], Field(description="여유율, 기본 0.10")] = None,
    f_float: Annotated[Optional[float], Field(description="플로트 계수, 기본 1.10")] = None,
    c_twist: Optional[float] = None,
    c_tension: Optional[float] = None,
    output: Literal["compact", "full", "csv", "json"] = "compact",
) -> str:
    try:
        y_bg = {"count_notation": yarn, "work_strands": strands, "cone_weight_g": cone_g}
        y_fg = {"count_notation": fg_yarn or yarn, "work_strands": fg_strands or strands,
                "cone_weight_g": fg_cone_g or cone_g}
        counts = {"bg": bg, "fg": fg} if bg is not None and fg is not None else None
        stats = ({"max_float": {"x": max_float}, "over_5_float_spans": over_5_float_spans or 0}
                 if max_float is not None else None)
        swatch = ({"mass_g": swatch_mass_g, "wales": swatch_wales, "courses": swatch_courses}
                  if swatch_mass_g and swatch_wales and swatch_courses else None)
        corr = {k: v for k, v in {"waste": waste, "f_float": f_float, "c_twist": c_twist,
                                  "c_tension": c_tension}.items() if v is not None}
        q = quote(yarn_bg=y_bg, yarn_fg=y_fg, wales=wales, courses=courses, width_cm=width_cm,
                  height_cm=height_cm, wales_per_10cm=wales_per_10cm, courses_per_10cm=courses_per_10cm,
                  stitch_width_mm_=stitch_width_mm, ratio_bg=ratio_bg, ratio_fg=ratio_fg,
                  stitch_counts=counts, grid_stats=stats, swatch=swatch, correction=corr or None)
        if output == "csv":
            return to_csv(q)
        if output == "json":
            return to_json(q)
        return _ok(q if output == "full" else compact_quote(q))
    except (YarnCalcError, KeyError, TypeError) as e:
        return _err(e)


def _slim(schema):
    """Drop auto titles and Optional's anyOf/null so each tool listing costs fewer tokens.
    Validation is unchanged: the function signature still checks every argument."""
    if isinstance(schema, dict):
        schema.pop("title", None)
        any_of = schema.get("anyOf")
        if any_of and len(any_of) == 2 and {"type": "null"} in any_of:
            schema.update(next(x for x in any_of if x != {"type": "null"}))
            schema.pop("anyOf")
            if schema.get("default", 0) is None:
                schema.pop("default")
        for v in list(schema.values()):
            _slim(v)
    elif isinstance(schema, list):
        for v in schema:
            _slim(v)
    return schema


def _slim_all_tools():
    tm = getattr(mcp, "_tool_manager", None)
    for t in (getattr(tm, "_tools", {}) or {}).values():
        try:
            _slim(t.parameters)
        except Exception:  # never break the server over a cosmetic optimisation
            pass


_slim_all_tools()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if a.http:
        import uvicorn
        uvicorn.run("app:app", host=a.host, port=a.port)
    else:
        mcp.run()
