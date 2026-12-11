# FGL-12-B Web, AI 이미지 v1, v2 비교 증적

- 담당: B(상준). Frontend, Game은 `FGL-12-A.md`(A).
- 측정일: 2026-12-11 KST, 소스 기준 main `eb06fc0`.
- 저장소, 기존 PR, Notion을 확인했지만 Web/AI 실측 결과가 없었다. 그래서 이번에 처음 측정했다.

## 1. 대상과 방법

본 문서의 v1/v2는 main `eb06fc0`의 동일한 애플리케이션 소스와 의존성을 기준으로 Dockerfile 최적화 전후를 비교한 이미지다. ECR 배포 태그인 eks-v2/eks-v3와는 별개의 버전 구분이다.

| 버전 | Dockerfile | 구성 |
|---|---|---|
| v1 (AS-IS, 비교용) | `services/{web,ai}/Dockerfile.v1` | 단일 단계, 전체 `python:3.12` 이미지, 소스 전체(`COPY . .`) 후 시스템 pip에 직접 설치 |
| v2 (TO-BE, 운영) | `services/{web,ai}/Dockerfile` | 2단계 빌드, `python:3.12-slim` digest 고정, venv만 최종 단계로 복사, `requirements.txt`를 소스보다 먼저 복사 |

- 두 버전은 소스, `requirements.txt`, 실행 사용자(uid 10001), 플랫폼이 같다. 다른 것은 빌드 방식뿐이다.
- v1은 Game v1(`services/game/Dockerfile.v1`)과 같은 원칙으로 만들었다. 다만 흔한 AS-IS 형태대로 소스를 의존성보다 먼저 복사해서, 소스가 바뀌면 의존성 레이어 캐시가 무효화된다.

환경:
- Windows 11, Docker Engine 29.8.1(amd64, containerd 이미지 저장소), buildx v0.37.1.
- 대상 `linux/amd64`. 호스트와 아키텍처가 같아 에뮬레이션 없이 빌드했다.
- 기본 이미지(`python:3.12`, `python:3.12-slim`)는 미리 받아 둔 상태라, 빌드 시간에 이미지 내려받는 시간은 들어가지 않는다.

```bash
# 서비스 디렉터리에서 (services/web, services/ai)
docker buildx build --platform linux/amd64 --no-cache -f Dockerfile.v1 -t foglio-<svc>:fgl12-v1 --load .
docker buildx build --platform linux/amd64 --no-cache -f Dockerfile    -t foglio-<svc>:fgl12-v2 --load .
# 같은 명령에서 --no-cache만 빼고 다시 실행 (캐시 있음)
echo "# FGL-12 build cache check" >> app/api/health.py   # 소스 1개 변경
docker buildx build --platform linux/amd64 -f Dockerfile.v1 -t foglio-<svc>:fgl12-v1-src --load .
docker buildx build --platform linux/amd64 -f Dockerfile    -t foglio-<svc>:fgl12-v2-src --load .
git checkout -- app/api/health.py

docker image ls                                   # DISK USAGE(압축 해제), CONTENT SIZE(압축)
docker image inspect <img> --format '{{.Architecture}} {{.Config.User}}'
docker run --rm --user 0 --entrypoint sh <img> -c 'du -sxm /'
docker run -d -p 127.0.0.1:<port>:8000 [-e DATABASE_URL=sqlite:////data/foglio.db] <img>
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:<port>/api/health/{live,ready}
docker run --rm -v //var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 \
  image --severity HIGH,CRITICAL --format json --quiet <img>
```

## 2. 결과

### 2-1. Web

| 항목 | v1 | v2 | 변화 |
|---|---|---|---|
| 압축 크기(CONTENT SIZE) | 499 MB | 89.1 MB | −82.1% |
| 압축 해제(DISK USAGE) | 1.86 GB | 357 MB | −80.8% |
| 컨테이너 안 `du -sxm /` | 1281 MB | 252 MB | −80.3% |
| 빌드, 캐시 없음 | 70.2 s | 42.4 s | −39.6% |
| 빌드, 캐시 있음 | 6.6 s | 6.3 s | 비슷함 |
| 빌드, 소스 1개 변경 | 36.4 s | 3.8 s | −89.6% |
| 아키텍처 / 사용자 | amd64 / app(10001) | amd64 / app(10001) | 같음 |
| live / ready | 200 / 200 | 200 / 200 | 같음 |
| Trivy CRITICAL / HIGH | 5 / 487 | 0 / 56 | |
| 이미지 ID | `sha256:50549c02…5975` | `sha256:2676ac5e…82a5` | |

- Web은 기본 DB 경로(`./foglio.db`, `/app`)에 non-root 사용자가 쓸 수 없어서, v1과 v2 모두 기동하자마자 종료됐다.
- EKS와 같은 `DATABASE_URL=sqlite:////data/foglio.db`를 주자 둘 다 정상 기동했다.

### 2-2. AI

| 항목 | v1 | v2 | 변화 |
|---|---|---|---|
| 압축 크기(CONTENT SIZE) | 490 MB | 83.8 MB | −82.9% |
| 압축 해제(DISK USAGE) | 1.85 GB | 350 MB | −81.1% |
| 컨테이너 안 `du -sxm /` | 1277 MB | 251 MB | −80.3% |
| 빌드, 캐시 없음 | 35.6 s | 37.9 s | +6.5% |
| 빌드, 캐시 있음 | 4.1 s | 4.3 s | 비슷함 |
| 빌드, 소스 1개 변경 | 33.3 s | 5.6 s | −83.2% |
| 아키텍처 / 사용자 | amd64 / app(10001) | amd64 / app(10001) | 같음 |
| live / ready | 200 / 200 | 200 / 200 | 같음 |
| Trivy CRITICAL / HIGH | 5 / 487 | 0 / 56 | |
| 이미지 ID | `sha256:4a554d5c…0532` | `sha256:8dad84a7…5da7` | |

- AI는 캐시 없이 빌드할 때 v2가 조금 느렸다. v2는 단계가 둘이라 venv를 만들고 최종 단계로 복사하는 시간이 추가되기 때문이다. v1은 전체 이미지에 이미 들어 있는 도구를 그대로 쓴다.
- 반복 개발에서 자주 하는 소스 변경 빌드는 v2가 83% 빨랐다.

## 3. 보안 검사 해석

- 도구는 Trivy 0.58.1(`aquasec/trivy@sha256:ab70a022…22c7`)이고, 취약점 DB는 2026-12-11 01:20 UTC 기준이다. HIGH와 CRITICAL만 집계했다.
- 개수는 패키지 단위다. 같은 CVE가 여러 패키지에 걸리면 각각 센다.
- **v1 CRITICAL 5건**은 모두 전체 이미지에만 들어 있는 OS 패키지다: `libxml2`, `libxml2-dev`, `linux-libc-dev` 2건, `openssh-client`.
  - 수정판이 있는 것은 `linux-libc-dev` 1건뿐이다.
  - v1은 비교용으로만 쓰고 ECR에 올리지 않는다. 배포하지 않는다.
- **v2 HIGH 56건**은 모두 Debian 13.8 OS 패키지다(`python:3.12-slim`). Python 의존성에서 나온 HIGH/CRITICAL은 0건이다.
  - 수정판이 있는 것은 9건: glibc(`libc6`, `libc-bin`), OpenSSL(`libssl3t64`, `openssl`, `openssl-provider-legacy`), `libzstd1`.
  - 남은 위험: 이 서비스들은 ALB 뒤에서 내부 경로가 막혀 있고, 컨테이너는 non-root로 실행된다.
  - 대응 계획: 다음 이미지 갱신 때 Dockerfile의 `python:3.12-slim` digest를 수정 패키지가 포함된 최신 digest로 올리고, 다시 빌드하고 다시 검사한다.

## 4. v2가 작고 빠른 이유

1. 기본 이미지: `python:3.12-slim`은 컴파일러, 헤더, 문서가 없다. 그래서 크기 차이 대부분과 CRITICAL 5건이 사라졌다.
2. 멀티 스테이지: 빌드 단계에서 만든 `/opt/venv`만 최종 이미지로 옮긴다. pip 캐시도 남기지 않는다(`--no-cache-dir`).
3. 레이어 순서: `requirements.txt`를 먼저 복사해 설치하고 소스는 마지막에 복사한다. 소스만 바뀌면 의존성 레이어를 다시 쓴다(소스 변경 빌드 −83~90%).
4. 빌드 컨텍스트: `.dockerignore`가 `tests`, `requirements-dev.txt`, `*.db`, `.env*`를 빼서, 비밀값과 로컬 DB가 이미지에 들어가지 않는다.

## 5. EKS 배포용 이미지 (ECR)

- 기존 저장소 `foglio-web`, `foglio-ai`를 재사용했다. 설정은 IMMUTABLE, scan on push, AES256이고, Terraform `force_delete = false`다.
- 새 태그만 push했다. 기존 이미지는 덮어쓰거나 지우지 않았다.

| 저장소:태그 | 빌드 기준 | 태그 digest(OCI index) | amd64 manifest digest | ECR 크기 |
|---|---|---|---|---|
| foglio-web:eks-v2 | `e9d6c7b` | `sha256:055f53d3eb097f3a713b1c41871842807d8633fe894815f5adb316cca32002cb` | `sha256:5a3237c36274bbbcdb647ef5c0d68da90c5294a21d27b97efd29429d7a487972` | 89.1 MB |
| foglio-web:eks-v3 | `eb06fc0` | `sha256:0579249386fb35209ad0ba617f784c84c352cb5de85ca728e87cdafa6dd707ea` | `sha256:3bbd3e1e255ddf6fca6e98f24856da20d8a29614430b9719bf9a0b42f376c7f3` | 89.1 MB |
| foglio-ai:eks-v2 | `e9d6c7b` | `sha256:f3356d7a7c790572bcc6f2eb1d8f55dc36cf1a380bc43f2251183e55ca248121` | `sha256:c0b0456b25225fff25d9e1f5b076ea251ac5df4bbfbe16fa2fa44bc9c6ae5739` | 79.3 MB |
| foglio-ai:eks-v3 | `eb06fc0` | `sha256:9aff2c7834dae35e600c7b89de0509f80ec2335fc9a224f486f68d643b04abd3` | `sha256:ad0988b6d56d7dcefc747e08de6879964d4607206ba28040d653bee835d93a1c` | 83.8 MB |

비교용 AI v2(2장)와 ECR AI 이미지의 압축 크기 차이:

- 비교용 AI v2의 압축 크기는 83.8 MB이며, 빌드 기준은 `eb06fc0`이다.
- ECR eks-v2의 빌드 기준은 `e9d6c7b`이며 압축 크기는 79.3 MB이다.
- ECR eks-v3의 빌드 기준은 `eb06fc0`이며 압축 크기는 83.8 MB이다.
- 차이(약 4.5 MB)는 PR #43의 의존성 추가 때문이다. Dockerfile 차이가 아니다.
  - `git diff e9d6c7b eb06fc0 -- services/ai/requirements.txt`: `openai==3.66.0` 1줄 추가(커밋 `2547338`, PR #43). Web `requirements.txt`는 변경 없음.
  - 이미지 안 설치 패키지(`importlib.metadata`, 재빌드 없이 실행만 해서 확인): eks-v2 29개 → eks-v3 35개. 추가 6개는 `openai`, `httpx2`, `httpcore2`, `jiter`, `sniffio`, `truststore`이다. 고정하지 않은 하위 의존성 `botocore` 1.44.21 → 1.44.23, `idna` 3.21 → 3.22도 빌드 시점에 따라 바뀌었다.
  - ECR amd64 manifest 레이어 비교(`aws ecr batch-get-image`): 기본 이미지 레이어 4개는 digest가 같다. venv 레이어가 35,970,105 → 40,447,822 B(+4.48 MB), 소스 레이어가 32,070 → 47,759 B(+15.7 KB)로 늘었다. 압축 해제 기준 `/opt/venv`는 95,592 KB → 129,076 KB이다.
  - 비교용 AI v2(`fgl12-v2`, `sha256:8dad84a7…5da7`)는 eks-v3와 설치 패키지 목록이 같고, `/app` 파일 해시(`find /app -type f ! -name '*.pyc'`의 sha256 목록 해시)도 `be2fe174`로 같다. eks-v2는 `88623471`이다. 그래서 비교용 v2의 빌드 기준이 `eb06fc0`임을 확인했다.
- 2장은 같은 소스 기준의 Dockerfile 최적화 비교이므로 기존 측정값과 감소율은 그대로 둔다.

- v2와 v3는 내용이 다르다.
  - 앱 소스 해시: Web `893e4620` → `f04ddb24`, AI `36e16f9a` → `72e3b36b`.
  - AI는 `pip freeze` 해시도 다르다(#43에서 의존성 1개 추가).
  - 같은 이미지에 태그만 바꾼 것이 아니다.
- `e9d6c7b`와 `eb06fc0` 사이에 `services/web/migrations` 변경이 없다. 그래서 v2와 v3 사이에서 버전을 바꾸거나 되돌려도 SQLite 스키마가 호환된다.
- 4개 이미지 공통 검사 결과:
  - 사용자 uid 10001, `/api/health/live`, `/api/health/ready` 모두 200
  - 이미지 안 `.env` 파일 0개, AWS 키·API 키 관련 환경변수 0개
  - Trivy: CRITICAL 0, HIGH 56(수정 가능 9)
- ECR 기본 스캔(amd64 manifest 기준, 4개 모두 COMPLETE): HIGH 16, MEDIUM 11, LOW 3, CRITICAL 0.
  - Trivy와 ECR은 취약점 DB와 집계 단위가 달라서 개수가 다르다.
- 태그 digest가 index인 이유: buildx 기본 provenance 첨부 때문에 OCI index로 올라갔다. index 안에 amd64 이미지 하나와 attestation manifest 하나가 있다.
- Deployment에는 태그 digest(index)를 적는다. 노드가 그 안에서 amd64 manifest를 고른다.
