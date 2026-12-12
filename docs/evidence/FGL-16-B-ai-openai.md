# FGL-16-B EKS AI 모델 공급자를 OpenAI(gpt-6-luna)로 전환

브랜치 `infra/FGL-16-ai-openai-b` (기준 `origin/main` a429e07, AI 이미지 eks-v4).

## 변경

| 파일 | 내용 |
|---|---|
| `deploy/k8s/base/ai/configmap.yaml` | `AI_PROVIDER: openai`, `OPENAI_MODEL_ID: gpt-6-luna`, `OPENAI_CHAT_REASONING_EFFORT: medium` 추가. Bedrock 설정은 롤백용으로 그대로 |
| `deploy/k8s/base/ai/deployment.yaml` | Pod 템플릿 주석 `foglio/config-rev`. ConfigMap·Secret은 `envFrom`이라 바뀌어도 Pod가 다시 뜨지 않으므로, 이 값을 올려 Argo Sync만으로 롤링 교체한다 |
| `deploy/k8s/SECRETS.md` | `foglio-ai-secrets`에 `OPENAI_API_KEY` 행 추가, "OpenAI 키 없음" 문구 수정, 키 하나만 더하는 방법 |

키노 채팅 추론 강도는 `medium`(사용자 결정)이다. FGL-09-B-R3 측정에서 medium은 low보다 지연이 약 2배였으므로 적용 후 응답 시간을 확인한다(키노 제한 90초). 취향 리포트·퀴즈 `low`, 추천어 `none`은 코드 기본값이고, 모델은 모두 `OPENAI_MODEL_ID`다. Bedrock Pod Identity와 IAM은 바꾸지 않는다.

## 적용 순서

1. **Secret 먼저**: `foglio-ai-secrets`에 `OPENAI_API_KEY`를 더한다. 기존 키(`AI_WEB_INTERNAL_TOKEN`, `GAME_AI_INTERNAL_TOKEN`)는 건드리지 않는다. 실행 중인 Pod는 영향 없다(`envFrom`은 시작할 때만 읽음).
   - 값은 저장소 밖 env 파일(`OPENAI_API_KEY=...` 한 줄)에서 읽는다. 값은 화면·이력·증적에 출력하지 않는다.

   ```bash
   kubectl -n foglio create secret generic tmp --from-env-file=<저장소 밖 파일> --dry-run=client -o json \
     | python -c "import json,sys; print(json.dumps({'data': json.load(sys.stdin)['data']}))" > <임시 patch 파일>
   kubectl -n foglio patch secret foglio-ai-secrets --type merge --patch-file <임시 patch 파일>
   rm <임시 patch 파일>
   kubectl -n foglio get secret foglio-ai-secrets -o jsonpath='{.data}' | python -c "import json,sys; print(sorted(json.load(sys.stdin)))"
   ```

2. **이 PR 병합 → Argo CD `foglio-ai` 수동 Sync**. Secret 없이 Sync하면 AI가 `AI_PROVIDER=openai needs OPENAI_API_KEY`로 시작하지 않는다(이전 Pod는 롤링 업데이트라 남는다).
3. **확인**: Pod Ready, `/api/health/{live,ready}` 200, 키노 응답 로그의 모델·결과.

## 롤백

`AI_PROVIDER`를 지우거나 `bedrock`으로 바꾸고 `foglio/config-rev`를 올린 PR → 병합 → Sync. Secret의 `OPENAI_API_KEY`는 남아 있어도 Bedrock 모드에서는 쓰이지 않는다.

## 검증

- `kubectl kustomize deploy/k8s/base/ai` 렌더 성공, `AI_PROVIDER: openai`, `OPENAI_MODEL_ID: gpt-6-luna`, `foglio/config-rev` 확인.
- 적용 결과(Secret 키 이름, Sync, Pod, health, 키노 응답)는 적용 후 이 문서에 이어서 적는다.
