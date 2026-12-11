# Argo CD 운영 절차 (B 담당)

이 문서는 아직 실행하지 않은 절차다. 실제 설치와 Sync는 아래 전제를 만족한 뒤 B가 한다.

**전제**
- EKS 생성
- NodePool `foglio-workload` Ready
- general-purpose 비활성화(FGL-13-B-06)

| 파일 | 소유 | 내용 |
|---|---|---|
| `install/` | B | 공식 v3.6.6 non-HA `install.yaml` 고정 + `argocd-cm`, `argocd-rbac-cm` 덮어쓰기 |
| `project-foglio.yaml` | B | AppProject `foglio` |
| `foglio-web.yaml`, `foglio-ai.yaml` | B | Web(+공통 ConfigMap, StorageClass), AI |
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

5개 Application(A 3개 포함)이 모두 `https://github.com/Foglio-Archive/foglio.git`을 쓴다. 그래서 URL을 바꾸지 않는 **HTTPS + GitHub fine-grained token**을 기본으로 한다.

1. GitHub에서 fine-grained token을 만든다.
   - 소유자: Foglio-Archive. 조직 정책상 승인이 필요할 수 있다.
   - 저장소: `foglio` 하나
   - 권한: Contents 읽기 전용(Metadata 읽기는 자동 포함)
   - 만료일: 시연 종료 직후
2. 토큰은 저장소 밖 파일에만 둔다. 명령줄 인수나 PR에 쓰지 않는다. 등록은 대화형 입력으로 한다.

   ```powershell
   argocd repo add https://github.com/Foglio-Archive/foglio.git --username git --password (Get-Content $HOME/.foglio-secrets/gh-readonly-token) --project foglio
   ```

   - Argo CD 문서상 토큰 방식에서 사용자 이름은 비어 있지 않은 아무 문자열이면 된다.
   - 등록 뒤 셸 이력에서 해당 줄을 지운다. 또는 `--password`를 빼고 프롬프트로 입력한다.
3. 대안
   - GitHub App: Contents 읽기 전용. 조직 관리자가 설치해야 한다.
   - SSH Deploy Key: 쓰기 권한을 끈다. 이 경우 5개 Application의 `repoURL`을 모두 `git@github.com:...`으로 바꿔야 하므로 A와 협의해야 한다.
4. 공개 Helm 저장소(prometheus-community)는 자격 증명이 필요 없다.
5. 정리: 시연이 끝나면 `argocd repo rm` 후 GitHub에서 토큰을 폐기한다.

## 5. 등록과 Sync 순서

이미지 digest와 Secret을 준비하기 전에는 Application을 등록하거나 Sync하지 않는다.

1. `kubectl apply -f deploy/argocd/project-foglio.yaml`
2. Secret 생성(`deploy/k8s/SECRETS.md`)
3. `foglio-web` 등록 → B가 수동 Sync
   - 공통 ConfigMap `foglio-config`와 StorageClass가 먼저 생긴다. Frontend/Game이 이 ConfigMap을 참조한다.
4. `foglio-ai` → `foglio-game`, `foglio-frontend`
5. `foglio-monitoring` 최초 Sync는 B가 diff(CRD, ClusterRole, webhook)를 검토한 뒤 한다. 이후 수동 Sync는 A도 할 수 있다.

모든 Application은 자동 Sync가 없다.

## 6. RBAC 확인 (A 신원으로 직접)

`argocd login`을 `hyeji`로 한 뒤 아래를 확인한다. admin이나 impersonation 결과로 대신하지 않는다.

| 기대 | 확인 |
|---|---|
| 허용 | `argocd app get foglio-frontend` |
| 허용 | `argocd app sync foglio-game` |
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
