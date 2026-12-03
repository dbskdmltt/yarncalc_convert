"""원격 yarncalc MCP 서버 점검: health → 키 없이 접근 차단 → 키로 도구 목록·견적 계산.

사용법:  python check_remote.py https://yarncalc-convert.onrender.com
API 키는 실행 중에 물어봅니다 (화면에 표시되지 않음).
"""
import asyncio
import getpass
import json
import sys
import time
import urllib.error
import urllib.request

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

base = (sys.argv[1] if len(sys.argv) > 1 else "https://yarncalc-convert.onrender.com").rstrip("/")


def step(n, msg):
    print(f"\n[{n}] {msg}")


step(1, "health 확인 (무료 플랜이면 잠에서 깨는 데 최대 1분)")
t = time.time()
print("   ", urllib.request.urlopen(base + "/health", timeout=90).read().decode(), f"({time.time() - t:.1f}초)")

step(2, "키 없이 /mcp 접근 → 401이어야 정상")
try:
    urllib.request.urlopen(urllib.request.Request(base + "/mcp", data=b"{}", method="POST"), timeout=30)
    print("    ⚠ 키 없이 통과됨 — Render Environment에 YARNCALC_API_KEY가 있는지 확인")
except urllib.error.HTTPError as e:
    print("    ", e.code, "✓" if e.code == 401 else "⚠ 예상과 다름")

key = getpass.getpass("\nAPI 키 입력 (붙여넣고 Enter, 화면엔 안 보임): ").strip()


async def main():
    async with create_mcp_http_client(headers={"X-API-Key": key}) as hc:
        async with streamable_http_client(base + "/mcp", http_client=hc) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                step(3, "도구 목록")
                print("    ", [t.name for t in (await s.list_tools()).tools])
                step(4, "시나리오 1 견적 (2/24수 2합, 60×90cm, 26코 35단, 78:22)")
                y = {"count_notation": "2/24수", "work_strands": 2, "cone_weight_g": 100}
                t0 = time.time()
                r = await s.call_tool("yarncalc_quote", {
                    "yarn_bg": y, "yarn_fg": y, "width_cm": 60, "height_cm": 90,
                    "wales_per_10cm": 26, "courses_per_10cm": 35, "ratio_bg": 78, "ratio_fg": 22})
                d = json.loads(r.content[0].text)
                for c in d["colors"]:
                    print(f"     {c['label']}: {c['m']} m · {c['g']} g · {c['cones']}콘 (코 {c['stitch_pct']}% → 실 {c['length_pct']}%)")
                print(f"     합계: {d['total_m']} m · {d['total_g']} g   ({(time.time() - t0) * 1000:.0f} ms)")
                ok = (d["total_m"], d["total_g"]) == (1101.87, 183.6)
                print("\n✓ 제안서 값과 일치 — 원격 서버 정상" if ok else "\n⚠ 제안서 값과 다름")


try:
    asyncio.run(main())
except Exception as e:
    msg = str(e)
    print("\n⚠ 연결 실패:", msg[:300])
    if "401" in msg:
        print("   → 키가 틀렸습니다. Render Environment의 YARNCALC_API_KEY 값과 비교하세요.")
