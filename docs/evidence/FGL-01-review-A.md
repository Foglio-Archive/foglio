# FGL-01 사후 검토와 개선 (A)

- 작성일: 2026-12-10
- 검토자: A
- 대상: `1337bec` (FGL-01 Monorepo 및 개발 환경 초기 구성). PR 없이 main에 올라가 리뷰 기록이 없었다.
- 브랜치: `fix/FGL-01-review-followups` (기준: `main` `ea03b19`)

## 1. 검토 방법

`git show 1337bec`로 처음 추가된 파일(Compose, Dockerfile 4개, `.dockerignore`, `.env.example`, `ruff.toml`, CI, 각 서비스 `main.py`와 health, `frontend/next.config.ts`)을 읽고 `AGENTS.md` 규칙과 대조했다. 이후 커밋에서 이미 고쳐졌는지는 파일별 `git log`와 현재 내용으로 확인했다. 이 단계에서는 실행 테스트를 하지 않았다.

## 2. 결과

### 2-1. 잘 된 점

- 네 서비스 모두 root가 아닌 사용자로 실행한다(Frontend `USER node`, Python 서비스 `USER app`).
- Python 의존성은 모두 `==`로 고정했고 Ruff 설정은 루트 `ruff.toml` 하나로 공유한다.
- `.env.example`의 비밀값은 비어 있고 모든 빌드 컨텍스트에서 `.env*`를 제외한다. 설정은 `pydantic-settings`로 읽는다.
- 네 서비스 모두 live/ready 경로가 있고 초기 백엔드에는 `/internal`, `/metrics` 라우트가 없었다.

### 2-2. 개선이 필요했던 것

| 번호 | 내용 | 당시 위치 | 이 PR 전 상태 |
| --- | --- | --- | --- |
| 1 | `APP_ENV=development`일 때 FastAPI `debug`가 켜져 오류 응답에 traceback이 노출될 수 있다 | 세 서비스 `app/main.py` | Web(`5f8f5d0`), Game(`e8a8708`)은 이미 끔. AI만 남음 |
| 2 | CI가 이미지를 빌드만 하고 Compose 기동과 live/ready 응답은 확인하지 않는다 | `.github/workflows/pr-check.yml` | 그대로 |
| 3 | 베이스 이미지를 태그로만 지정해 같은 Dockerfile이라도 빌드 시점에 따라 다른 이미지가 될 수 있다 | Dockerfile 4개 | 그대로 |

### 2-3. 이미 고쳐진 것

- Web ready가 처음에는 DB 연결만 확인했다. `fa867a5`에서 마이그레이션 상태 확인이 추가되어 미적용 상태면 503을 돌려준다.
- 처음에는 Frontend 로컬 rewrites가 없었다. `97902ef`에서 공개 API 경로만 연결했고 `/internal`, `/metrics`는 연결하지 않는다.

## 3. 이 브랜치에서 고친 것

1. AI `debug` 끄기: `services/ai/app/main.py`에서 `debug` 인자를 지우고 Web과 같은 주석을 달았다. `tests/test_app_debug.py`로 `app.debug`가 `False`인지 확인한다.
2. CI Compose 단계: `pr-check.yml`에 `compose` job을 추가했다. `docker compose up --build -d --wait`로 4개를 띄운 뒤 live/ready 8개가 모두 200인지 확인한다. 실패하면 로그를 남기고 마지막에 `docker compose down -v`로 정리한다.
3. 베이스 이미지 digest 고정: 네 Dockerfile의 `FROM`을 태그와 digest를 함께 쓰는 형태로 바꿨다. 읽기 쉽도록 태그는 남겼고 실제로는 digest가 우선한다.
   - `node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4`
   - `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`
   - 값은 2026-12-10에 `docker buildx imagetools inspect`로 읽은 멀티 아키텍처 인덱스 digest다. 베이스 이미지 보안 패치를 받으려면 이 값을 직접 갱신해야 한다.

## 4. 실행한 확인

```bash
# services/ai
ruff check .
ruff format --check .
pytest -q
```

```text
All checks passed!
31 files already formatted
1 failed, 141 passed
```

실패한 1개는 `tests/test_deadline.py::test_bedrock_client_never_retries_past_the_budget`다. 같은 장비에서 수정 전 `main`을 돌려도 실패해서 이번 변경과 관계없는 기존 문제로 판단했다. 원인과 조치는 4-1에 적었다. 새로 추가한 `tests/test_app_debug.py`는 통과했다.

CI에 추가한 Compose 단계와 같은 명령을 로컬에서 실행했다.

```bash
docker compose up --build -d --wait --wait-timeout 300
# 8개 URL에 curl -w '%{http_code}'
docker compose down -v
```

```text
up exit=0 (39초)
http://localhost:3000/health/live 200
http://localhost:3000/health/ready 200
http://localhost:8000/api/health/live 200
http://localhost:8000/api/health/ready 200
http://localhost:8001/api/health/live 200
http://localhost:8001/api/health/ready 200
http://localhost:8002/api/health/live 200
http://localhost:8002/api/health/ready 200
```

빌드 로그에서 Frontend는 `node:24-alpine@sha256:0b019592717d...`, Python 서비스는 `python:3.12-slim@sha256:5b5fe805d367...`로 받은 것을 확인했다.

## 4-1. 추가: AI 테스트의 AWS 설정 격리 (2026-12-11)

main에 PR #32 를 합친 뒤에도 A 로컬에서는 `tests/test_deadline.py::test_bedrock_client_never_retries_past_the_budget`가 `MissingDependencyException`(botocore[crt] 필요)으로 실패했다. 테스트가 실제 botocore 자격 증명 체인을 타서 개발자 PC의 `~/.aws/config` 프로필과 IMDS(169.254.169.254)까지 읽었기 때문이다. CI에는 AWS 설정이 없어 통과했다.

`tests/conftest.py`에 모든 테스트에 적용되는 fixture를 추가해 AWS 설정 파일을 비우고 IMDS를 끄고 가짜 자격 증명을 넣었다.

```bash
# services/ai, 호스트 AWS 설정은 그대로 둔 상태
ruff check .
ruff format --check .
pytest -q
```

```text
All checks passed!
37 files already formatted
219 passed
```

## 5. 영향과 주의

- Compose job이 추가되어 PR마다 이미지 4개를 한 번 더 빌드한다. 기존 `docker` job과 캐시를 공유하지 않아 CI 시간이 늘어난다.
- `services/ai/app/main.py`는 PR #32 도 바꾸는 파일이다. 바뀐 줄은 서로 다르지만 #32 가 먼저 병합되면 이 브랜치에 main을 합쳐 다시 확인한다.
