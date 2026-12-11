# Argo CD 운영 절차 (B 담당)

이 문서는 아직 실행하지 않은 절차다. 실제 설치와 Sync는 아래 전제를 만족한 뒤 B가 한다.

**전제**
- EKS 생성
- NodePool `foglio-workload` Ready
- general-purpose는 비활성화하지 않는다(사용자 결정, 2026-12-11). 대신 `foglio-workload`에 `weight: 50`을 줘 먼저 선택되게 한다.

| 파일 | 소유 | 내용 |
|---|---|---|
| `install/` | B | 공식 v3.6.6 non-HA `install.yaml` 고정 + `argocd-cm`, `argocd-rbac-cm` 덮어쓰기 |
| `project-foglio.yaml` | B | AppProject `foglio`: 서비스 Application 5개 |
| `project-foglio-platform.yaml` | B | AppProject `foglio-platform`: B 전용. StorageClass, ConfigMap만 허용 |
| `foglio-platform.yaml` | B | 공통 ConfigMap `foglio-config` + StorageClass `foglio-gp3` |
| `foglio-web.yaml`, `foglio-ai.yaml` | B | Web(PVC 포함), AI |
| `foglio-frontend.yaml`, `foglio-game.yaml` | A (PR #34) | Frontend(+Ingress), Game |
| `../monitoring/argocd-application.yaml` | A (PR #37) | `foglio-monitoring` |

## 1. 설치

```powershell
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts -k deploy/argocd/install
kubectl -n argocd rollout status deploy/argocd-server
kubectl -n argocd get svc argocd-server   # TYPE이 ClusterIP인지 확인
```

- Argo CD v3.6은 Kubernetes 1.37을 테스트 버전에 포함한다(공식 설치 문서의 Tested versions).
- non-HA `install.yaml`은 Argo CD에 cluster-admin을 바인딩한다. 그래서 무엇을 Sync할 수 있는지는 AppProject와 RBAC로 제한한다.

## 2. 접속 (port-forward만 사용)

```powershell
kubectl -n argocd port-forward svc/argocd-server 8080:443
```

- 브라우저 주소는 `https://localhost:8080`이다. 자체 서명 인증서 경고가 뜬다.
- A는 `argocd` namespace에서 port-forward Role을 받는다(`deploy/k8s/cluster/a-operator-rbac.yaml`).
- Argo CD용 Ingress나 LoadBalancer는 만들지 않는다.

## 3. 관리자 비밀번호

1. 초기 비밀번호는 Secret `argocd-initial-admin-secret`에 있다. 화면에만 표시하고 어디에도 기록하지 않는다.
2. `argocd login localhost:8080 --username admin` 후 `argocd account update-password`로 바로 바꾼다.
3. 바꾼 비밀번호는 B 개인 비밀번호 관리자에만 보관한다.
4. `kubectl -n argocd delete secret argocd-initial-admin-secret`으로 초기 Secret을 지운다.
5. A 계정 `hyeji`: `argocd account update-password --account hyeji --current-password <admin 비밀번호> --new-password <새 비밀번호>`.
   - 새 비밀번호는 별도 경로로 전달한다.
   - A가 처음 로그인한 뒤 본인이 다시 바꾼다.

## 4. Private 저장소 연결 (읽기 전용)

6개 Application(A 3개 포함)이 모두 `https://github.com/Foglio-Archive/foglio.git`을 쓴다. 그래서 URL을 바꾸지 않는 **HTTPS + GitHub fine-grained token**을 기본으로 한다.

1. GitHub에서 fine-grained token을 만든다.
   - 소유자: Foglio-Archive. 조직 정책상 승인이 필요할 수 있다.
   - 저장소: `foglio` 하나
   - 권한: Contents 읽기 전용(Metadata 읽기는 자동 포함)
   - 만료일: 시연 종료 직후
2. 토큰은 저장소 밖에만 둔다. 명령줄 인수, PR, 채팅에 쓰지 않는다. `--password`를 빼고 프롬프트에 붙여 넣는다.

   ```powershell
   argocd repo add https://github.com/Foglio-Archive/foglio.git --username git
   ```

   - Argo CD 문서상 토큰 방식에서 사용자 이름은 비어 있지 않은 아무 문자열이면 된다.
   - `--project`를 붙이지 않는다. 프로젝트 범위 자격 증명은 그 프로젝트만 쓸 수 있어서 `foglio-platform`이 Clone하지 못한다. 어느 프로젝트가 이 저장소를 쓰는지는 각 AppProject의 `sourceRepos`가 정한다.
3. 대안
   - GitHub App: Contents 읽기 전용. 조직 관리자가 설치해야 한다.
   - SSH Deploy Key: 쓰기 권한을 끈다. 이 경우 5개 Application의 `repoURL`을 모두 `git@github.com:...`으로 바꿔야 하므로 A와 협의해야 한다.
4. 공개 Helm 저장소(prometheus-community)는 자격 증명이 필요 없다.
5. 정리: 시연이 끝나면 `argocd repo rm` 후 GitHub에서 토큰을 폐기한다.

## 5. 등록과 Sync 순서

이미지 digest와 Secret을 준비하기 전에는 서비스 Application을 등록하거나 Sync하지 않는다. 모든 Application은 자동 Sync가 없다.

1. `kubectl apply -f deploy/argocd/project-foglio.yaml -f deploy/argocd/project-foglio-platform.yaml`
2. `foglio-platform` 등록 → B 수동 Sync → `foglio-config`와 `foglio-gp3` 생성 확인
   - 서비스 Application은 이 ConfigMap과 StorageClass가 있어야 기동한다.
3. Secret 생성(`deploy/k8s/SECRETS.md`)
4. `foglio-web`: SES 조건(`deploy/k8s/README.md` 1장)을 마친 뒤 등록 → B Sync
5. `foglio-ai` → B Sync
6. `foglio-game`, `foglio-frontend`(A Application)
   - `foglio-frontend`는 IngressClassParams에 `REPLACE_B_CIDR`가 남아 있으면 Sync하지 않는다(7장).
7. `foglio-monitoring`
   - 최초 Sync와 차트 버전(`targetRevision`)이 바뀐 뒤의 첫 Sync는 B가 한다. CRD, ClusterRole, webhook diff를 검토한 뒤 Sync한다.
   - 처음에는 A에게 `foglio-monitoring` Sync 권한이 없다(`argocd-rbac-cm`에서 주석 처리). B 최초 Sync가 끝나면 그 줄을 되살리는 PR을 올리고, A 리뷰 뒤 `argocd-rbac-cm`을 다시 적용한다.
   - 그 뒤 같은 버전의 재Sync는 A도 할 수 있다. A는 override 권한이 없어 다른 버전이나 revision으로 Sync할 수 없다.

공통 자원 소유 규칙:
- `deploy/k8s/base/common`, `deploy/k8s/storage`는 `foglio-platform`만 source로 쓴다.
- 다른 Application이 같은 자원을 관리하면 Argo CD가 SharedResourceWarning을 띄운다. 이 경고가 보이면 Sync하지 않는다.

## 6. RBAC 확인 (A 신원으로 직접)

`argocd login`을 `hyeji`로 한 뒤 아래를 확인한다. admin이나 impersonation 결과로 대신하지 않는다.

| 기대 | 확인 |
|---|---|
| 허용 | `argocd app get foglio-frontend` |
| 허용 | `argocd app sync foglio-game` |
| 거부(B 최초 Sync 전) | `argocd app sync foglio-monitoring` |
| 허용 | `argocd app logs foglio-monitoring` |
| 거부 | `argocd app get foglio-web` |
| 거부 | `argocd app sync foglio-frontend --revision <다른 SHA>` (override 필요) |
| 거부 | `argocd app set ...` |
| 거부 | `argocd app delete ...` |
| 거부 | `argocd app create ...` |
| 거부 | `argocd repo add ...` |
| 거부 | `argocd cluster add ...` |
| 거부 | `argocd account list` |
| 거부 | `argocd proj create ...` |
| 거부 | `argocd app get foglio-platform` |
| 거부 | `argocd proj get foglio-platform` |

## 7. ALB 허용 CIDR: B 로컬 관리안 (A 합의 전, 미적용)

개인 IP를 Git에 두지 않으면서 Argo CD와 충돌하지 않게 하는 제안이다. A PR #34는 수정하지 않았다. 아래 1번은 A가 직접 하는 변경이다.

**핵심:** IngressClassParams `foglio-alb`를 어떤 Application도 관리하지 않게 하고, B가 저장소 밖 파일로 직접 적용한다.

- Argo CD는 자기 tracking annotation이 붙은 자원만 Application 자원으로 본다.
- 그래서 `kubectl apply`로 만든 IngressClassParams는 어느 Application의 diff에도 잡히지 않는다. OutOfSync나 prune 대상이 되지 않는다.
- 두 프로젝트 모두 orphaned resource 감시를 켜지 않았다.

| 단계 | 담당 | 내용 |
|---|---|---|
| 1 | A | `deploy/k8s/base/ingress/kustomization.yaml`에서 `ingressclassparams.yaml`을 빼고 파일을 지운다. IngressClass `foglio-alb`의 `spec.parameters`(이름 참조)는 그대로 둔다 |
| 2 | B | `project-foglio.yaml`의 `clusterResourceWhitelist`에서 `IngressClassParams`를 뺀다. 어떤 서비스 Application도 이 자원을 만들거나 덮어쓸 수 없게 된다 |
| 3 | B | 저장소 밖 `$HOME/.foglio-secrets/ingressclassparams.yaml`에 A /32와 B /32를 넣는다. 나머지 spec은 A 원본과 같게 유지한다 |
| 4 | B | `foglio-frontend` Sync 전에 `kubectl apply -f $HOME/.foglio-secrets/ingressclassparams.yaml` |
| 5 | B | IP가 바뀌면 3~4를 반복한다. 커밋과 Sync는 필요 없다 |

- 순서: 1과 2를 같은 시기에 main에 병합한다. 4는 `foglio-frontend` 첫 Sync보다 먼저 한다.
  - 4가 늦으면 IngressClass가 존재하지 않는 params를 가리키므로 Ingress가 ALB를 만들지 못한다.
- 1·2 전에는 A 파일의 `REPLACE_B_CIDR`가 남아 있다. 이 상태로는 `foglio-frontend`를 Sync하지 않는다.
- A의 CIDR도 같은 파일로 옮겨지므로, A IP가 바뀌면 B에게 알려야 한다.
- 비용: 없음. ALB는 IngressClassParams가 있을 때 한 번 만들어진다.

