# FGL-16-B OTT 공급자 매핑 자동 동기화 증적

작성: B(상준), 2026-12-12 KST. 브랜치 `fix/FGL-16-provider-sync-b`(main `4f55265` 기준).

## 배경

- CHECKPOINT B에서 새 SQLite DB는 OTT 7개가 모두 `available_for_filter=0`이었다. 그래서 Web `/internal/movies/query`가 400 INVALID_QUERY를 돌려주고, 키노 추천이 UPSTREAM_UNAVAILABLE로 실패했다.
- 그때는 운영 Web Pod에서 `python -m app.services.providers sync`를 수동으로 실행해 해결했다(`FGL-16-B-checkpoint-b.md` 6.2).

## 변경

| 파일 | 내용 |
|---|---|
| `services/web/app/services/providers.py` | `unmapped_codes()`: 검증된 코드 중 활성이 아니거나 TMDB ID가 다른 코드를 읽기만 해서 찾는다. `ensure()`: 빠진 코드만 기존 `sync()`로 갱신한다. 예외를 밖으로 던지지 않고, 모두 활성이 됐을 때만 True를 돌려준다 |
| `services/web/app/prestart.py` | 시드 확인 뒤 `providers.ensure()` 호출. 실패해도 종료 코드는 0이라 uvicorn이 뜬다. `app.providers` 로그를 INFO로 보이게 했다 |
| `services/web/tests/test_provider_ensure.py` | 신규 테스트 5개 |
| `README.md` | 자동 동기화 동작, 로그, 재시도와 수동 복구 절차 |

동작 규칙:

- 모두 정상이면 TMDB를 부르지 않는다(`provider mapping ok ... (TMDB not called)`).
- 빠진 코드만 `sync()`에 넘긴다. 이미 맞는 행(로고 포함)은 다시 쓰지 않는다.
- `sync()`는 TMDB 응답을 받기 전에는 쓰지 않는다. 그래서 장애 때 기존 매핑이 지워지지 않는다. 행을 만들거나 지우지 않고, `user_providers`는 건드리지 않는다.
- TMDB 오류가 나면 `ERROR ... provider sync failed ... retry: python -m app.services.providers sync`를 남기고, 성공 로그는 남기지 않는다. TMDB 목록에 없는 ID가 있으면 `provider sync incomplete`(ERROR)다.
- TMDB 클라이언트 설정(5초 timeout, 재시도 2회)을 그대로 써서, 장애 때 기동이 늘어지는 시간도 그 범위 안이다.

## 검증

### 정적 검사와 단위 테스트

```text
services/web$ ruff check .            → All checks passed!
services/web$ ruff format --check .   → 91 files already formatted
services/web$ pytest -q               → 875 passed (139.04s)
```

신규 테스트 (`tests/test_provider_ensure.py`, 가짜 TMDB 사용):

| 테스트 | 확인 내용 |
|---|---|
| fresh DB + 재실행 | prestart가 7개를 활성화하고 쿠팡플레이는 0이다. 두 번째 실행에서 TMDB 호출이 늘지 않는다(1회 유지) |
| 부분 누락 | wavve만 빠진 상태에서 wavve만 갱신한다. netflix의 기존 logo_path는 유지된다 |
| TMDB 503 | prestart 종료 코드 0, 행 변화 없음, ERROR 로그에 retry 명령이 있다. 성공 로그는 없다 |
| 목록에 ID 없음 | TVING이 TMDB 목록에 없으면 `ensure()`가 False이고 incomplete ERROR를 남긴다. 나머지는 적용된다 |
| 사용자 구독 | netflix, wavve 구독 사용자의 `user_providers`와 `/api/me/settings`가 그대로다 |

### 로컬 Docker (compose 프로젝트 `provsync`, 전용 볼륨)

- 실제 TMDB 토큰과 로컬 `.env`를 썼다. 운영 DB, PVC, Secret, ECR은 쓰지 않았다.
- 2026-12-12 15:16~15:19 KST. 결과 표기: `코드=[TMDB ID]/available_for_filter`.

| # | 시나리오 | Web 로그(`app.providers`) | 결과 |
|---|---|---|---|
| 1 | 새 볼륨 첫 기동 | `provider mapping missing: apple_tv, disney_plus, netflix, prime_video, tving, watcha, wavve; syncing from TMDB` → `provider sync done: updated ...(7개)` | 7개 `/1`, coupang_play `[]/0`, ready 200 |
| 2 | 정상 DB 재시작 | `provider mapping ok: 7 verified codes active (TMDB not called)` | 변화 없음, live/ready 200 |
| 3 | 사용자 가입·온보딩(netflix, wavve) | — | register 201, onboard 200, settings `['netflix', 'wavve']` |
| 4 | wavve 누락 후 재시작 | `provider mapping missing: wavve` → `provider sync done: updated wavve` | wavve `[356]/1`, `user_providers` 2행 유지, settings 유지 |
| 5 | 키노 OTT 추천 | AI `outcome=ok model_calls=2 tool_calls=1` | SSE `start`, `delta` 3, `movies`, `done`. 인터스텔라, 인셉션, 매트릭스. Web `/internal/movies/query` 200 ×4 |
| 6 | TMDB 실패(잘못된 토큰) + tving 누락 후 재생성 | `tmdb rejected request status=401` → `ERROR ... provider sync failed: TMDB UPSTREAM_UNAVAILABLE; existing mappings kept, API starts (retry: ...)` | live/ready 200, tving `[]/0` 그대로, 다른 행·settings 유지 |
| 7 | 정상 토큰으로 재생성(재시도) | `provider mapping missing: tving` → `provider sync done: updated tving` | tving `[1883]/1`. 이어서 수동 `python -m app.services.providers sync` → `updated: (none)` |

- 키노 첫 시도는 AI가 400을 돌려줬다. 원인은 Git Bash curl 인자로 한글 본문을 보낼 때 깨진 인코딩이었다. UTF-8 파일(`--data-binary @file`)로 다시 보내 위 결과를 얻었다. Web 매핑과는 관계없다.
- 통합 기동(`docker compose up --build -d`, 15:22): frontend, web, ai, game 모두 healthy. 8개 live/ready 엔드포인트 모두 200.
- 검증 뒤 `provsync` 컨테이너와 볼륨을 지웠다. 기존 `foglio_web-data` 볼륨은 그대로다.

## 하지 않은 것

- 새 이미지 빌드·ECR push, EKS 반영, 운영 Pod 명령 실행. 이것들은 별도 승인을 받는다.
- 운영 DB는 CHECKPOINT B 수동 sync로 이미 7개가 활성이다. 그래서 반영 후 첫 기동은 `provider mapping ok`(TMDB 미호출)가 될 것으로 예상하지만, 아직 확인하지 않았다.
