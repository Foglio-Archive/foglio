# FGL-16-B Web·AI·Frontend eks-v4 이미지와 digest 반영

브랜치 `infra/FGL-16-eks-v4-b` (기준 `origin/main` 1917fab). 이 PR은 매니페스트 digest만 바꾼다. Argo CD Sync는 병합 후 별도 승인으로 진행한다.

## 이미지에 들어간 변경

main `1917fab` = PR #70(백엔드) + PR #71(프론트엔드) 병합 결과.

| 서비스 | 주요 변경 |
|---|---|
| Web | 전체 범위 OTT 필터 허용, Netflix 광고형(1796) 숨김, 내부 `person` 액션, `/api/movies` 배우·감독 이름 검색(`matched_person`) |
| AI | 키노 `search_person_movies` 도구, 오타 추천어 `POST /api/ai/search/suggest`, 프롬프트 kino-v4 |
| Frontend | FGL-16 화면 개선 묶음(탐색·상세·마이페이지·홈·키노 이미지·프로필 이미지·파비콘) |
| Game | 변경 없음, 그대로 둔다 |

DB 스키마 변경 없음. AI 새 설정 변수 `OPENAI_SUGGEST_MODEL_ID`, `OPENAI_SUGGEST_REASONING_EFFORT`, `BEDROCK_SUGGEST_MODEL_ID`는 비워 두면 기존 모델 설정을 쓰므로 EKS ConfigMap·Secret 변경이 필요 없다.

## 빌드와 게시 (실제 실행)

깨끗한 작업트리에서 `git checkout --detach origin/main` → HEAD `1917fab`, `git status --porcelain` 빈 값 확인 후:

```bash
aws ecr get-login-password --region ap-northeast-2 | docker login --username AWS --password-stdin <ECR>
cd services/web && docker buildx build --platform linux/amd64 -t <ECR>/foglio-web:eks-v4 --push .
cd services/ai  && docker buildx build --platform linux/amd64 -t <ECR>/foglio-ai:eks-v4 --push .
docker buildx build --platform linux/amd64 \
  --build-arg WEB_INTERNAL_URL=http://foglio-web.foglio.svc.cluster.local:8000 \
  --build-arg AI_INTERNAL_URL=http://foglio-ai.foglio.svc.cluster.local:8000 \
  --build-arg GAME_INTERNAL_URL=http://foglio-game.foglio.svc.cluster.local:8000 \
  -t <ECR>/foglio-frontend:eks-v4 -f frontend/Dockerfile --push frontend
```

Frontend 빌드 인수는 `docs/evidence/FGL-15-A-k8s.md` 4절의 인계 명령과 같다. 세 명령 모두 exit 0.

- 게시 전 `aws ecr describe-images --image-ids imageTag=eks-v4`로 세 저장소 모두 `eks-v4`가 없음을 확인했다.
- 저장소는 IMMUTABLE이라 기존 태그·이미지는 덮어쓰거나 지우지 않았다.

## 결과 (`aws ecr describe-images`, `docker buildx imagetools inspect`)

| 이미지 | 빌드 기준 | index digest | 플랫폼 | 크기 |
|---|---|---|---|---|
| foglio-web:eks-v4 | 1917fab | `sha256:4ad48e34a007784a5e024427da91b735e1c33681dd703ebbb0c8dd61dc91a344` | linux/amd64 | 89.1 MB |
| foglio-ai:eks-v4 | 1917fab | `sha256:4e83a27f2ebc4f155485a426f10777ffb7153ef4001ed99f59d6ac7772907c80` | linux/amd64 | 83.8 MB |
| foglio-frontend:eks-v4 | 1917fab | `sha256:87f72adc7c4aab0f2914d20673ddf22bb6cba20074488362561ae73d6086edc6` | linux/amd64 | 81.4 MB |

이미지 내용 확인(ECR에서 pull 후 실행):

| 확인 | 결과 |
|---|---|
| 실행 사용자·아키텍처 (`docker image inspect`) | web `app amd64`, ai `app amd64`, frontend `node amd64` (non-root) |
| AI 프롬프트 버전 | `PROMPT_VERSION = "kino-v4"`, `suggest` 모듈 있음 |
| Web 새 코드 | `HIDDEN_PROVIDER_IDS`, `person_match` 있음 |
| Frontend 정적 파일 | `public/avatars/1~8.png`, `public/kino/` 5개, `public/ott/v2/` 8개 |
| Frontend rewrites 목적지 | `.next/routes-manifest.json`에 `foglio-web.foglio.svc.cluster.local` |

## 매니페스트 변경

| 파일 | 이전 (eks-v2) | 이후 (eks-v4) |
|---|---|---|
| `deploy/k8s/base/web/deployment.yaml` | `sha256:055f53d3…` | `sha256:4ad48e34…` |
| `deploy/k8s/base/ai/deployment.yaml` | `sha256:f3356d7a…` | `sha256:4e83a27f…` |
| `deploy/k8s/base/frontend/deployment.yaml` | `sha256:cae17f78…` | `sha256:87f72adc…` |

`kubectl kustomize deploy/k8s/base/{web,ai,frontend}` 렌더 결과에 각각 새 digest만 나온다(Argo Application 경로와 같음).

## 다음 단계 (별도 승인)

1. 이 PR 병합
2. Argo CD `foglio-web`, `foglio-ai`, `foglio-frontend` 수동 Sync → Pod Ready, `/api/health/{live,ready}` 200, 화면 확인
3. 롤백: 이 PR을 revert하는 PR(이전 eks-v2 digest) 병합 후 Sync. `kubectl set image`는 쓰지 않는다.
