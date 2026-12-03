"""시연용: PNG 도안 → 원격 yarncalc 서버에서 격자 추출 → 견적.

사용법:
  python demo_png.py samples/demo-qr-v3-74x111.png --wales 74 --courses 111
  python demo_png.py my_ayab_pattern.png          (AYAB: 1픽셀 = 1코, 크기 자동)
옵션: --yarn 2/15수  --strands 1  --stitch-mm 4.5  --cone 100  --url https://yarncalc-convert.onrender.com
API 키는 실행 중에 물어봅니다 (화면에 표시되지 않음).
"""
import argparse
import asyncio
import base64
import getpass
import json
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

ap = argparse.ArgumentParser()
ap.add_argument("png")
ap.add_argument("--wales", type=int, help="도안 가로 코 수 (생략 시 이미지 픽셀 폭 = AYAB 방식)")
ap.add_argument("--courses", type=int, help="도안 세로 단 수 (생략 시 이미지 픽셀 높이)")
ap.add_argument("--yarn", default="2/15수")
ap.add_argument("--strands", type=int, default=1)
ap.add_argument("--stitch-mm", type=float, default=4.5)
ap.add_argument("--cone", type=float, default=100)
ap.add_argument("--url", default="https://yarncalc-convert.onrender.com")
a = ap.parse_args()

png = Path(a.png)
key = getpass.getpass("API 키 (화면엔 안 보임): ").strip()


def pause(s=0.8):
    time.sleep(s)


async def main():
    async with create_mcp_http_client(headers={"X-API-Key": key}) as hc:
        async with streamable_http_client(a.url.rstrip("/") + "/mcp", http_client=hc) as st:
            async with ClientSession(st[0], st[1]) as s:
                await s.initialize()

                grid = f"{a.wales}코 × {a.courses}단 격자" if a.wales else "1픽셀 = 1코"
                print(f"\n① 도안 이미지 전송  {png.name}  ({png.stat().st_size / 1024:.1f} KB, {grid})")
                pause()
                t = time.time()
                r = await s.call_tool("yarncalc_parse_grid", {
                    "image_base64": base64.b64encode(png.read_bytes()).decode(),
                    "target_wales": a.wales, "target_courses": a.courses})
                g = json.loads(r.content[0].text)
                if not g["ok"]:
                    print("   ⚠", g["error"]); return
                print(f"   → 서버에서 이진화·격자 샘플링 완료 ({(time.time() - t) * 1000:.0f} ms)\n")
                pause()
                print("② 도안 추출 결과")
                print(f"   코×단        {g['wales']} × {g['courses']} = {g['stitches']:,}코")
                print(f"   배경         {g['bg']:,}코 ({g['bg_pct']}%)")
                print(f"   포인트       {g['fg']:,}코 ({g['fg_pct']}%)")
                print(f"   최대 플로트  {g['max_float']}코")
                print(f"   5코 초과     {g['over_5_float_spans']}구간\n")
                pause(1.5)

                y = {"count_notation": a.yarn, "work_strands": a.strands, "cone_weight_g": a.cone}
                print(f"③ 견적 계산  실 {a.yarn} {a.strands}합 · 코 폭 {a.stitch_mm} mm · 콘 {a.cone:g} g")
                pause()
                r = await s.call_tool("yarncalc_quote", {
                    "yarn_bg": y, "yarn_fg": y, "stitch_width_mm": a.stitch_mm,
                    "bg": g["bg"], "fg": g["fg"], "max_float": g["max_float"],
                    "over_5_float_spans": g["over_5_float_spans"]})
                d = json.loads(r.content[0].text)
                print(f"   {'색':<6}{'길이':>10}{'중량':>9}{'콘':>5}{'1콘당':>7}   코 비율 → 실 비율")
                for c in d["colors"]:
                    print(f"   {c['label']:<6}{c['m']:>8.2f} m{c['g']:>7.1f} g{c['cones']:>4}{c['pieces_per_cone']:>5}장"
                          f"   {c['stitch_pct']:>5}% → {c['length_pct']}%")
                print(f"   {'합계':<6}{d['total_m']:>8.2f} m{d['total_g']:>7.1f} g")
                print(f"\n   단색으로 뜨면 {d['single_color_g']} g → 2색은 {d['total_g']} g")
                for w in d["warnings"]:
                    print("   ⚠", w)


asyncio.run(main())
