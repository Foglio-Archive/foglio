# Kubernetes Secret 생성 절차 (B 담당)

실제 값은 Git, Terraform 변수·State·Plan, PR, 증적 어디에도 남기지 않는다. Secret은 Argo CD가 관리하지 않는다. B가 클러스터 관리자 권한으로 직접 만든다. A는 Secret을 조회하거나 만들 수 없다(AmazonEKSViewPolicy).

## 1. 필요한 Secret과 키

| Secret (namespace) | 키 | 사용처 | 값 규칙 |
|---|---|---|---|
| `foglio-web-secrets` (foglio) | `TMDB_API_TOKEN` | Web → TMDB | TMDB v4 읽기 토큰 |
| | `OTP_HMAC_SECRET` | Web OTP 해시 | 32자 이상 무작위. 비개발 환경에서 짧으면 Web이 시작하지 않는다 |
| | `AI_WEB_INTERNAL_TOKEN` | AI → Web `/internal` | AI Secret의 같은 키와 같은 값 |
| | `GAME_WEB_INTERNAL_TOKEN` | Game → Web `/internal` | Game Secret의 같은 키와 같은 값 |
| | `SES_FROM_EMAIL` | OTP 발신 주소 | SES 인증 identity. 개인 이메일이라 ConfigMap 대신 Secret에 둔다 |
| `foglio-ai-secrets` (foglio) | `AI_WEB_INTERNAL_TOKEN` | AI → Web | Web 값과 같음 |
| | `GAME_AI_INTERNAL_TOKEN` | Game → AI `/internal` | Game 값과 같음 |
| | `OPENAI_API_KEY` | AI → OpenAI (FGL-16-B, `AI_PROVIDER=openai`) | OpenAI 프로젝트 API 키. 이 키가 없는데 `AI_PROVIDER=openai`이면 AI가 시작하지 않는다 |
| `foglio-game-internal` (foglio, A 계약 PR #34) | `GAME_WEB_INTERNAL_TOKEN` | Game → Web | Web 값과 같음 |
| | `GAME_AI_INTERNAL_TOKEN` | Game → AI | AI 값과 같음 |
| `grafana-admin` (monitoring, A 계약 PR #37) | `admin-user`, `admin-password` | Grafana 관리자 | 무작위 비밀번호 |

- 정적 AWS 키는 넣지 않는다. Bedrock은 Pod Identity(`foglio-ai`), SES는 Pod Identity(`foglio-web`)로 호출한다.
- 현재 코드에는 JWT 서명 키가 없다(세션은 DB). AI는 ConfigMap `AI_PROVIDER`로 OpenAI와 Bedrock 중 하나를 쓴다. OpenAI면 위 표의 `OPENAI_API_KEY`가 필요하다. 코드가 바뀌면 이 표를 먼저 고친다.
- 기존 Secret에 키 하나만 더할 때(예: `OPENAI_API_KEY`)는 다른 키 값을 다시 입력하지 않도록 `kubectl patch`로 그 키만 넣는다. 값은 저장소 밖 env 파일에서 읽어 patch하고, 값 자체는 출력하지 않는다. 절차는 `docs/evidence/FGL-16-B-ai-openai.md`.
- 헤더 이름(`X-Foglio-Game-Token`, `X-Foglio-AI-Token`)은 비밀이 아니다. 코드 기본값을 쓴다.

## 2. 생성 절차

전제:
- EKS `foglio-eks` ACTIVE(2026-12-11 10:43 KST)와 namespace 생성(2026-12-11) 뒤 진행한다. general-purpose 비활성화는 하지 않기로 했다(사용자 결정).
- namespace `foglio`, `monitoring`이 있어야 한다.
- B 관리자 kubeconfig를 사용한다.

1. 값 파일을 **저장소 밖**에 만든다(예: `$HOME/.foglio-secrets/`, 권한은 본인만). 토큰은 무작위로 생성한다.

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

2. 서비스별 env 파일(`KEY=value` 줄)로 Secret을 만든다. 값을 명령줄 인수로 넘기지 않아야 셸 이력에 남지 않는다.

   ```powershell
   kubectl -n foglio create secret generic foglio-web-secrets --from-env-file=$HOME/.foglio-secrets/web.env
   kubectl -n foglio create secret generic foglio-ai-secrets --from-env-file=$HOME/.foglio-secrets/ai.env
   kubectl -n foglio create secret generic foglio-game-internal --from-env-file=$HOME/.foglio-secrets/game.env
   kubectl -n monitoring create secret generic grafana-admin --from-env-file=$HOME/.foglio-secrets/grafana.env
   ```

3. 키 이름만 확인한다(값 출력 금지).

   ```powershell
   kubectl -n foglio get secret foglio-web-secrets -o jsonpath='{.data}' | python -c "import json,sys; print(sorted(json.load(sys.stdin)))"
   ```

4. 공유 토큰 3쌍이 같은 값인지 확인한다. 해시만 비교한다.
   - `AI_WEB_INTERNAL_TOKEN`: Web, AI
   - `GAME_WEB_INTERNAL_TOKEN`: Web, Game
   - `GAME_AI_INTERNAL_TOKEN`: AI, Game

5. Grafana 비밀번호는 별도 경로로 A에게 전달한다. 채팅, PR, Notion 본문에는 쓰지 않는다.

6. 값을 바꿀 때
   - 같은 이름의 Secret을 다시 만든다: `kubectl delete secret` 후 `create`
   - 해당 Deployment를 `kubectl rollout restart` 한다.
   - 공유 토큰은 양쪽을 함께 바꾼다.
