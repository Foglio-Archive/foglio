# FGL-12-A Frontend, Game 이미지 v1, v2 비교 증적

- 작업일: 2026-12-10
- 브랜치: `infra/FGL-12-frontend-image` (기준: `main` `51d06c1`)
- 담당: A (Frontend, Game 이미지)
- 범위: 강사 미션 02. 같은 소스로 처음 만든 이미지(v1)와 개선한 이미지(v2)를 빌드해 크기, 빌드 시간, 아키텍처, 실행 사용자, 보안 검사, 기능을 비교한다.

## 1. 목적

EKS에 올릴 이미지는 작고, 다시 빌드할 때 빠르고, root가 아닌 사용자로 돌아가야 한다. 이 문서는 지금 쓰는 Dockerfile(v2)이 단순하게 만든 이미지(v1)보다 실제로 얼마나 나은지 숫자로 남긴다.

v1은 일부러 망가뜨린 이미지가 아니다. 팀 규칙대로 처음 컨테이너를 만들 때 흔히 쓰는 단순하지만 정상 동작하는 형태로 만들었다. 두 이미지 모두 같은 소스, 같은 lockfile(`package-lock.json`, `requirements.txt`), 같은 플랫폼으로 빌드했고, 둘 다 non-root 사용자로 실행되며 Health Check를 통과한다. 차이는 빌드 방식뿐이다.

| 서비스 | v1 | v2 |
|---|---|---|
| Frontend | `frontend/Dockerfile.v1`: `node:24` 단일 단계, 소스 전체 복사 후 `npm ci`와 `npm run build`, `npx next start`로 실행 | `frontend/Dockerfile`: `node:24-alpine` 3단계(deps, builder, 실행), Next.js standalone 출력만 복사, `node server.js`로 실행 |
| Game | `services/game/Dockerfile.v1`: `python:3.12` 단일 단계, 시스템 pip에 바로 설치 | `services/game/Dockerfile`: `python:3.12-slim` 2단계, builder에서 가상환경을 만들고 실행 단계에는 가상환경과 `app`만 복사 |

## 2. 환경

- 빌드 장비: macOS 27.2, Apple 칩(arm64), Docker Engine 29.8.1, buildx v0.37.1
- 대상 플랫폼: `linux/amd64` (EKS 노드와 같은 아키텍처). arm64 Mac에서 amd64 이미지를 만들기 때문에 buildx가 에뮬레이션으로 빌드하고, 실행 확인도 에뮬레이션 위에서 했다.
- 에뮬레이션은 네이티브보다 느리다. 아래 빌드 시간은 amd64 CI 러너에서 잰 값보다 길게 나오므로 절대값보다 v1과 v2의 상대 비교로 읽는다.
- 이미지 크기는 `docker image ls`의 CONTENT SIZE(레지스트리로 올라가는 압축 기준)를 기준으로 삼았다. 컨테이너 안 파일시스템 크기(압축 해제 후)는 `du -sxm /`로 따로 쟀다.
- 보안 검사: Trivy 0.58.1 컨테이너(`aquasec/trivy:0.58.1`), HIGH와 CRITICAL만. 취약점 DB는 2026-12-10 기준이다. `docker scout`는 로그인하지 않은 상태라 결과가 나오지 않아 Trivy로 대신했다.

## 3. 실행한 명령

### 3-1. 빌드와 빌드 시간

캐시 없음, 캐시 있음, 소스 1개 변경 세 경우를 차례로 재고 걸린 시간을 기록했다. 소스 변경은 Frontend `app/layout.tsx`, Game `app/api/health.py`에 주석 한 줄을 붙였다가 측정 후 `git checkout`으로 되돌렸다.

```bash
# Frontend (저장소 루트에서)
docker buildx build --platform linux/amd64 --no-cache -f frontend/Dockerfile.v1 -t foglio-frontend:v1 --load frontend
docker buildx build --platform linux/amd64 --no-cache -f frontend/Dockerfile -t foglio-frontend:v2 --load frontend
# 같은 명령에서 --no-cache만 빼고 다시 실행 (캐시 있음)
# app/layout.tsx 한 줄 수정 후 다시 실행 (소스 1개 변경)

# Game
cd services/game
docker buildx build --platform linux/amd64 --no-cache -f Dockerfile.v1 -t foglio-game:v1 --load .
docker buildx build --platform linux/amd64 --no-cache -f Dockerfile -t foglio-game:v2 --load .
docker buildx build --platform linux/amd64 -f Dockerfile.v1 -t foglio-game:v1 --load .
docker buildx build --platform linux/amd64 -f Dockerfile -t foglio-game:v2 --load .
echo "# FGL-12 build cache check" >> app/api/health.py
docker buildx build --platform linux/amd64 -f Dockerfile.v1 -t foglio-game:v1-src --load .
docker buildx build --platform linux/amd64 -f Dockerfile -t foglio-game:v2-src --load .
git checkout -- app/api/health.py
```

### 3-2. 크기, 아키텍처, 사용자

```bash
docker image ls --filter reference='foglio-frontend:v*'
docker image ls --filter reference='foglio-game:v*'
docker image inspect foglio-game:v1 --format '{{.Architecture}} {{.Os}} {{.Config.User}}'
docker run --rm --platform linux/amd64 --user 0 --entrypoint sh foglio-game:v1 -c 'du -sxm /'
```

Frontend, Game 각 v1, v2에 같은 명령을 실행했다.

### 3-3. 기능 확인

```bash
# Frontend
docker run -d --rm --platform linux/amd64 -p 13001:3000 foglio-frontend:v1
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:13001/health/ready
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:13001/login

# Game
docker run -d --rm --platform linux/amd64 --name fgl12-game-v1 -p 18081:8000 foglio-game:v1
curl -s -w ' %{http_code}\n' http://127.0.0.1:18081/api/health/live
curl -s -w ' %{http_code}\n' http://127.0.0.1:18081/api/health/ready
docker exec fgl12-game-v1 id
```

v2는 포트만 바꿔 같은 방식으로 확인했다. 호스트 포트는 다른 컨테이너와 겹치지 않게 고른 임의 값이다.

### 3-4. 보안 검사

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 \
  image --severity HIGH,CRITICAL --format table foglio-frontend:v1
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 \
  image --severity HIGH,CRITICAL --format json --quiet foglio-frontend:v1 > frontend-v1.json
```

이미지 4개 모두 같은 명령을 실행했고, 등급별 개수는 JSON 결과의 `Results[].Vulnerabilities[].Severity`를 세어 얻었다. 개수는 패키지 단위다. 같은 CVE가 여러 패키지(예: `zlib1g`, `zlib1g-dev`)에 걸리면 각각 센다.

## 4. 비교 결과

### 4-1. Frontend

| 항목 | v1 | v2 |
|---|---|---|
| 이미지 이름과 태그 | `foglio-frontend:v1` | `foglio-frontend:v2` |
| Base Image | `node:24` (Debian 12) | `node:24-alpine` (Alpine 3.25.0) |
| 이미지 크기 (CONTENT SIZE) | 705MB | 78.2MB |
| 파일시스템 크기 (압축 해제) | 1,873MB | 217MB |
| 빌드 시간: 캐시 없음 | 100초 | 54초 |
| 빌드 시간: 캐시 있음 | 2초 | 1초 |
| 빌드 시간: 소스 1개 변경 | 64초 | 26초 |
| CPU 아키텍처 | amd64 | amd64 |
| 실행 사용자 | `node` (uid 1000) | `node` (uid 1000) |
| 보안 검사 결과 (HIGH/CRITICAL) | CRITICAL 22, HIGH 747 | CRITICAL 0, HIGH 22 |
| 기능 확인 | `/health/ready` 200, `/login` 200 | `/health/ready` 200, `/login` 200 |

이미지 크기 감소율: (705 - 78.2) / 705 x 100 = 88.9%. 압축 해제 기준으로는 (1,873 - 217) / 1,873 x 100 = 88.4%.

### 4-2. Game

| 항목 | v1 | v2 |
|---|---|---|
| 이미지 이름과 태그 | `foglio-game:v1` | `foglio-game:v2` |
| Base Image | `python:3.12` (Debian 13) | `python:3.12-slim` (Debian 13) |
| 이미지 크기 (CONTENT SIZE) | 444MB | 60.2MB |
| 파일시스템 크기 (압축 해제) | 1,184MB | 181MB |
| 빌드 시간: 캐시 없음 | 28.2초 | 14.8초 |
| 빌드 시간: 캐시 있음 | 0.9초 | 0.7초 |
| 빌드 시간: 소스 1개 변경 | 0.8초 | 0.7초 |
| CPU 아키텍처 | amd64 | amd64 |
| 실행 사용자 | `app` (uid 10001) | `app` (uid 10001) |
| 보안 검사 결과 (HIGH/CRITICAL) | CRITICAL 6, HIGH 482 | CRITICAL 0, HIGH 56 |
| 기능 확인 | `/api/health/live` 200, `/api/health/ready` 200 | `/api/health/live` 200, `/api/health/ready` 200 |

이미지 크기 감소율: (444 - 60.2) / 444 x 100 = 86.4%. 압축 해제 기준으로는 (1,184 - 181) / 1,184 x 100 = 84.7%.

## 5. 보안 검사 해석

### 5-1. Frontend

v1의 769건은 모두 Debian OS 패키지(747건)와 npm에 들어 있는 `tar`(22건)에서 나왔다. OS 패키지 쪽은 `linux-libc-dev`(커널 헤더, 283건), ImageMagick, OpenEXR, GLib, Kerberos처럼 `node:24` 전체 이미지가 빌드 도구로 미리 깔아 둔 것들이다. Next.js 서버는 이 라이브러리를 쓰지 않는다. CRITICAL 22건(고유 CVE 12개) 가운데 수정 버전이 나온 것은 `linux-libc-dev`의 CVE-2026-139281 하나뿐이고, 나머지는 Debian이 아직 고치지 않았거나(`affected`, `fix_deferred`) 고치지 않기로 한 것(`will_not_fix`, zlib CVE-2023-45853)이다. 컨테이너는 호스트 커널을 쓰므로 커널 헤더 패키지는 실행에 영향이 없다. v1에서 이 숫자를 줄이는 가장 확실한 방법은 패키지를 하나씩 고치는 것이 아니라 베이스 이미지를 작게 바꾸는 것이고, v2가 그 방식이다.

v2에 남은 HIGH 22건은 모두 같은 패키지다. `node:24-alpine`에 기본으로 들어 있는 npm의 하위 패키지 `tar` 7.5.22(`/usr/local/lib/node_modules/npm/node_modules/tar`)이며, 수정 버전(7.5.24, 8.0.0 이상)이 나와 있다. v1의 node-pkg 22건도 같은 패키지다. 앱의 `node_modules`에서는 HIGH, CRITICAL이 나오지 않았다. v2는 `node server.js`로 실행하므로 npm과 그 안의 `tar`를 실행 중에 불러오지 않고, 외부 압축 파일을 푸는 경로도 없다. 실행 중 영향은 낮다고 판단한다. 후속으로 실행 단계에서 npm을 지우거나(`rm -rf /usr/local/lib/node_modules/npm`) 새 Node 패치 이미지가 나오면 베이스를 올리는 방법을 검토한다. 이번 작업에서는 바꾸지 않았다.

### 5-2. Game

v1의 488건은 모두 Debian OS 패키지에서 나왔고 Python 패키지(FastAPI, uvicorn, pydantic)에서는 나오지 않았다. CRITICAL 6건은 `linux-libc-dev` 3건(2건은 6.12.121-1에서 수정), `openssh-client` 1건, `libxml2`, `libxml2-dev` 2건이다. 모두 `python:3.12` 전체 이미지에 빌드 도구로 들어 있는 패키지이고 Game 서비스는 쓰지 않는다. slim 베이스인 v2에는 이 패키지들이 없어 CRITICAL이 0건이 됐다.

v2의 HIGH 56건은 `util-linux` 계열(`mount`, `libblkid1` 등), `libsqlite3-0`, `openssl`, `libc6`, `perl-base`처럼 slim 이미지에도 남는 기본 OS 패키지다. 이 중 9건은 수정 버전이 있다.

| CVE | 패키지 | 설치 버전 | 수정 버전 |
|---|---|---|---|
| CVE-2026-107494, CVE-2026-124709 | `openssl`, `libssl3t64`, `openssl-provider-legacy` | 3.5.9-1~deb13u1 | 3.5.10-1~deb13u1 |
| CVE-2026-136270 | `libc6`, `libc-bin` | 2.41-12+deb13u5 | 2.41-12+deb13u6 |
| CVE-2026-124851 | `libzstd1` | 1.5.7+dfsg-1 | 1.5.7+dfsg-1+deb13u1 |

Game은 HTTP로 요청을 받기만 하고 밖으로 TLS 연결을 열지 않으므로 OpenSSL 취약점이 실제로 쓰일 경로는 좁다. 다만 `libc6`는 모든 프로세스가 쓰므로, 수정 버전이 반영된 `python:3.12-slim` 새 태그로 다시 빌드하는 것을 후속 작업으로 둔다. 나머지 47건은 Debian에서 아직 수정 버전이 없다.

## 6. v2가 작고 빠른 이유

### 6-1. 레이어 순서

Frontend v1은 소스 전체를 복사한 뒤 `npm ci`를 실행한다. 그래서 `app/layout.tsx` 하나만 바꿔도 COPY 레이어가 바뀌고, 그 뒤의 `npm ci`까지 캐시가 깨져 의존성을 처음부터 다시 받는다(64초). v2는 `package.json`과 `package-lock.json`만 먼저 복사해 `npm ci`를 하므로, 소스만 바꾸면 의존성 단계는 캐시를 쓰고 `npm run build`만 다시 돈다(26초).

Game은 v1도 `requirements.txt`를 먼저 복사해 `pip install`을 한 뒤 `app`을 복사한다. 소스만 바꾸면 두 버전 모두 마지막 COPY 레이어만 다시 만들어 1초 안에 끝난다. Game에서 v1과 v2의 차이는 소스 변경 빌드가 아니라 캐시 없는 빌드와 크기에서 드러난다.

### 6-2. 멀티 스테이지

v2는 빌드 단계와 실행 단계를 나눈다. Frontend는 deps와 builder 단계에서 의존성 설치와 빌드를 하고, 실행 단계에는 `.next/standalone`, `.next/static`, `public`만 복사한다. Game은 builder에서 `/opt/venv` 가상환경을 만들고 실행 단계에는 가상환경과 `app` 폴더만 가져온다. 빌드에만 필요한 파일과 캐시는 최종 이미지에 남지 않는다.

### 6-3. alpine, slim 베이스

`node:24`와 `python:3.12` 전체 이미지는 컴파일러, 헤더, ImageMagick 같은 빌드용 패키지를 미리 담고 있다. v2는 `node:24-alpine`, `python:3.12-slim`을 써서 실행에 필요한 것만 남겼다. 크기 감소의 대부분과 CRITICAL 0건이 여기서 나왔다. 캐시 없는 빌드가 빨라진 것도 받아서 풀어야 할 베이스 레이어가 작기 때문이다.

### 6-4. Next.js standalone 출력

`next.config.ts`의 `output: "standalone"`은 서버 실행에 실제로 필요한 파일만 추려 `.next/standalone`에 모은다. v1은 `node_modules` 전체와 소스, 빌드 결과를 모두 안고 `next start`로 실행하지만, v2는 추려진 파일과 `server.js`만으로 실행한다.

### 6-5. 개발 의존성 제외

Frontend v1에는 ESLint, TypeScript 같은 devDependencies가 든 `node_modules`가 그대로 남는다. v2는 builder 단계에서만 이것들을 쓰고 실행 이미지에는 standalone이 고른 런타임 파일만 들어간다. Game v2도 `requirements.txt`만 설치하고, `.dockerignore`로 `tests`와 `requirements-dev.txt`를 빌드 컨텍스트에서 뺀다.

## 7. 결론

- 크기: Frontend 88.9%, Game 86.4% 줄었다(CONTENT SIZE 기준).
- 빌드 시간: 캐시 없는 빌드는 두 서비스 모두 약 절반으로 줄었다. 소스 1개 변경 빌드는 Frontend가 64초에서 26초로 줄었고, Game은 v1부터 레이어 순서가 맞아 둘 다 1초 안이다.
- 보안: CRITICAL은 두 서비스 모두 0건이 됐다. 남은 HIGH는 Frontend의 npm 내장 `tar`, Game의 slim 기본 OS 패키지이며, 실행 경로 영향과 후속 조치는 5장에 적었다.
- 아키텍처(amd64)와 non-root 실행 사용자, Health Check 결과는 v1과 v2가 같다. 기능을 잃지 않고 이미지만 가벼워졌다.
