# YarnCalc FairIsle — MCP 서버 + 계산 엔진

2026 비 마이 에이전트 공모전 (접수번호 0184, 차유나)

```
yarncalc/engine.py   번수 환산 · 코스 길이 · 견적 (순수 함수)
yarncalc/grid.py     CSV/이미지 2색 격자 추출 · 플로트 통계
yarncalc/report.py   CSV/JSON 내보내기
server.py            MCP 도구 3종: yarncalc_convert / yarncalc_parse_grid / yarncalc_quote
app.py               원격 배포용 (Streamable HTTP + 헤더 API 키 + /health)
Dockerfile, render.yaml  공개 HTTPS 배포 설정
agent/system_prompt.md  빌더 플랫폼 에이전트 지침
tests/test_scenarios.py 제안서 시나리오 1·2·3 검증
tools_make_demo_qr.py   데모용 QR 격자 CSV 생성기 (segno 필요)
```

## 실행
```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q                               # 시나리오 검증
python server.py                        # stdio
python server.py --http --port 8000     # 원격 모드 로컬 확인 (= uvicorn app:app)
```

## 토큰 절약 설계
- 도안은 `file_path` / `file_url`로 넘긴다. AI가 격자 내용을 다시 쓰지 않으므로 출력 토큰이 들지 않고, 옮겨 적다 생기는 오류도 없다.
- 도구 결과는 한 줄 JSON, 숫자만 (`quote` 시나리오 1 기준 5,864자 → 849자).
- CSV/JSON 내보내기는 `output="csv"|"json"`으로 요청할 때만. `output="full"`은 디버깅용 전체 결과.
- 도구 스키마에서 자동 생성 title·null 표기를 제거 (도구 목록 4,506자 → 2,604자).

## 반올림 규칙 (제안서 표와 일치시키는 규칙)
- 중간값은 float 그대로, 색별 값만 마지막에 반올림 (길이 0.01 m, 중량 0.1 g, Python `round`).
- **합계 = 표에 표시된 색별 값의 합.** 그래서 138.18 + 77.32 = 215.50, 34.5 + 19.3 = 53.8로 표가 항상 맞아떨어진다.
- 필요 콘 수·1콘당 장수는 반올림 전 중량으로 계산.

## 샘플 파일
- `samples/sample-qr-v3-74x111.csv` (공식 샘플)를 넣으면 `test_scenario2_official_csv_stats`가 자동 실행된다 (없으면 skip).
- `samples/demo-qr-v3-74x111.csv`는 구조만 같은 데모 QR이다 (포인트 2,580코, 5코 초과 504개 — 공식 샘플과 다름).

## 참고: 2색 총 길이는 배색 비율과 무관하다
색별 식을 더하면 (N_bg + N_fg) × (ℓ + w × f_float) 이므로, 같은 코×단·게이지·실이면 총 길이는 배색과 상관없이 같다. 배색이 바꾸는 것은 **색별 분배**와 **플로트 분포**다.

## 원격 배포 (카카오 빌더 연결 조건: Streamable HTTP + 공개 HTTPS + 헤더 API 키)
| 항목 | 값 |
|---|---|
| 엔드포인트 | `https://<서비스명>.onrender.com/mcp` |
| 전송 방식 | Streamable HTTP (stateless, JSON 응답) |
| 인증 | 헤더 `X-API-Key: <YARNCALC_API_KEY 값>` (`Authorization: Bearer` 도 허용) |
| 상태 확인 | `GET /health` (인증 없음) |
| 도구 | `yarncalc_convert`, `yarncalc_parse_grid`, `yarncalc_quote` |

원격 모드에서는 `file_path`가 꺼지고(서버 파일 읽기 차단), `file_url`은 공인 IP 주소만 허용한다(내부망·메타데이터 주소 차단).
도구 이름 구분자는 기본 `_`. 플랫폼이 점을 허용하고 제안서 표기와 맞추고 싶으면 `YARNCALC_TOOL_SEP=.`.
