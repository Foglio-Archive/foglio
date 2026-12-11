# FGL-09-B-R3 AI 모델 전환 검증 증적 (GPT-6 Luna 직접 연동)

## 1. 요약

| 항목 | 결과 |
|---|---|
| 기준 main | `47c79d2` (PR #30, #31, #32, #33 병합본). R3 브랜치에 일반 merge (`7d5e242`) |
| 작업 브랜치 | `fix/FGL-09-kino-recommendation-quality` (worktree `C:\dev\foglio\foglio-fgl09-r2`) |
| 최종 구성 | `AI_PROVIDER=openai`, `gpt-6-luna`, 추론 수준 채팅·취향·퀴즈 모두 **low** |
| 롤백 | `AI_PROVIDER=bedrock` + AI 컨테이너 재생성 → Nova 2 Lite (실측 확인) |
| 코드 기본값 | `AI_PROVIDER` 미설정 시 bedrock (OpenAI를 명시적으로 고르기 전까지 기존 환경 유지) |
| 안전성 | 허위 영화 0, 허위 OTT 0, 사용자 조건 위반 0, 퀴즈 정답 오류 0/30, 취향 통계 오류 0 |
| 남은 문제 | Luna는 분위기 질문에서 "맞는 영화 없음" 응답이 많다 (고정 후보 10/30, E2E 7/19) |

## 2. 모델 선택 과정

1. **GPT-6 Luna (Bedrock)**: `global.openai.gpt-6-luna`는 존재했지만 계정 모델 약관이 미수락 상태라 호출이 거부됐다(`agreementAvailability: NOT_AVAILABLE`). 약관 수락은 상업 계약이라 진행하지 않았다.
2. **Nova Pro (Bedrock, `apac.amazon.nova-pro-v1:0`)**: 호출은 가능했지만 채택하지 않았다(4절).
3. **Nova 2 Lite**: 서버 측 보완으로 R2 대비 입력 토큰과 응답 시간이 줄었다(4절). 다만 분위기 판단에 한계가 있다.
4. **GPT-6 Luna (OpenAI API 직접 호출)**: 이번 작업에서 연동하고 검증했다(5~10절).
5. **최종 선택**: Luna low.
   - 같은 후보 기준으로 분위기 점수 1.32 → 1.62, 0점 카드 7% → 0%로 올랐다.
   - 요청당 비용은 $0.0083 → $0.00048(-94%)로 줄었다.
   - 응답 중앙값은 같은 수준이다.
   - 대신 카드 0장 응답이 많다(10절). 이 점은 팀 결정 사항이다.

## 3. 변경 파일

| 파일 | 내용 |
|---|---|
| `services/ai/app/clients/openai_api.py` (신규) | Responses API 어댑터 |
| `services/ai/app/clients/llm.py` (신규) | 공급자 선택, `ModelError` |
| `services/ai/app/clients/bedrock.py` | 기능별 모델, Nova v1 greedy 설정, main 병합 해결 |
| `services/ai/app/core/config.py` | `AI_PROVIDER`, OpenAI 기능별 모델·추론 수준, 키 검증 |
| `services/ai/app/core/errors.py` | `ModelError` |
| `services/ai/app/services/orchestrator.py` | 공급자 경유 호출, deadline 전달, 캐시·추론 토큰 집계, R3 서버 보완 |
| `services/ai/app/services/taste.py`, `quiz.py` | 공급자 경유 호출, deadline 전달, 추천 이유 개선 |
| `services/ai/app/services/tools.py`, `prompts/kino_system.txt` | 후보 입력 축소, Nova 스키마, 프롬프트 보완 |
| `services/ai/requirements.txt` | `openai==3.66.0` |
| `compose.yaml`, `.env.example` | OpenAI 변수 (AI 서비스에만, 키는 빈 값) |
| `services/ai/tests/test_r3_*.py`, 기존 테스트 일부 | 신규·보완 테스트 (11절) |

## 4. Bedrock 단계 결과 (이전 실측, 같은 날)

고정 후보 비교(라운드 2)이며, Nova 2 Lite와 Nova Pro 모두 같은 코드·같은 후보로 각 48턴을 실행했다.

| 지표 | Nova 2 Lite | Nova Pro |
|---|---|---|
| 오류 | 0 | **12/48** (`ModelErrorException`) |
| 분위기 질문 카드 0장 | 5/30 | 19/30 |
| 응답 중앙값 / p95 | 4.44 / 7.08초 | 7.86 / 18.35초 |
| 요청당 비용 | $0.0074 | $0.0172 |

- Nova Pro는 AWS 권장 설정(temperature 0, topK 1, 출력 2048, 도구 스키마 정리)을 적용한 뒤에도 첫 호출의 25~34%가 실패했다. 원인은 출력 한도까지 생성하다 실패하는 현상으로 보이며, 채택하지 않았다.
- R3 서버 보완으로 Nova 2 Lite는 입력 토큰 22.1k → 17.1k, 응답 중앙값 6.0 → 4.44초가 됐다.

R3 서버 보완 내역 (모델과 무관하며 모두 유지):

- 재선택할 때 첫 답의 조건 유지
- 복합 조건 유지 ("잔잔한 액션")
- 지정 OTT 강제, 쿠팡플레이 미추정
- 이전 OTT 조건 해제 ("OTT 상관없이")
- 메시지에 쓴 장르 필수 적용, "X 빼고"는 제외 장르로 처리
- "장르는 아무거나", "아까 조건은 빼고" 처리
- 후속 질문을 인사로 오인한 경우 수정 턴 1회
- 추천 불가 후보를 모델 입력에서 제외
- 모델 출력의 `<thinking>` 제거

## 5. OpenAI 연동 구조

공급자 선택 (`clients/llm.py`):

- `AI_PROVIDER=openai|bedrock`, 기본값은 bedrock이다. 자동 전환은 없다.
- 키노·취향·퀴즈는 기존 Converse 형식(메시지, 블록, `stopReason`, `usage`)을 그대로 쓴다. 그래서 서비스 로직과 Bedrock 테스트는 바뀌지 않았다.

OpenAI 어댑터 (`clients/openai_api.py`):

- 입력 변환: 메시지는 입력 항목으로, `toolUse`는 `function_call`로, `toolResult`는 `function_call_output`(같은 `call_id`)으로 바꾼다. 앞선 응답의 reasoning 항목(암호화 내용 포함)은 순서대로 다시 넘긴다.
- 요청 설정:

| 설정 | 값 |
|---|---|
| `store` | `False` |
| `include` | `["reasoning.encrypted_content"]` |
| `reasoning.effort` | 기능별 설정값 |
| `max_output_tokens` | 기능 요청값과 4096 중 큰 값 (추론 토큰이 출력 예산을 함께 씀) |
| `temperature`, `top_p` | 보내지 않음 (실측: temperature는 400으로 거부) |
| SDK 재시도 | 0회 |
| timeout | 연결 3초, 읽기 30초와 남은 요청 기한 중 작은 값 |
| 도구 | 서버의 읽기 전용 function 4종만 (웹 검색 등 내장 도구 없음) |

- 응답이 `status != completed`(예: `max_output_tokens`)면 `ModelError("OpenAIIncomplete:…")`로 처리한다. 잘린 응답을 결과로 쓰지 않는다.
- 오류 코드:

| 원인 | 코드 |
|---|---|
| 401 | OpenAIAuthentication |
| 403 | OpenAIPermissionDenied |
| 404 | OpenAIModelNotFound |
| 429 일시 제한 | OpenAIRateLimited |
| 429 `insufficient_quota` | OpenAIQuotaExceeded |
| 400 | OpenAIBadRequest |
| 5xx | OpenAIServerError |
| 연결·시간 초과 | OpenAIConnection / OpenAITimeout |

  공개 응답은 기존과 같이 `AI_UNAVAILABLE`(retryable)이다. 사용자 로그인 오류(`AUTH_REQUIRED`)로 바꾸지 않는다.
- 설정 검증: `AI_PROVIDER=openai`인데 키가 없으면 시작 시 오류가 난다. 오류 메시지에 키 값은 나오지 않는다(테스트 T-04).
- 로그: `model=openai:gpt-6-luna:low`, 입력·출력·캐시·추론 토큰 수만 남긴다. 질문, 모델 원문, 추론 내용은 남기지 않는다.

## 6. 환경변수 (실제 키 값은 문서와 저장소에 없음)

```env
AI_PROVIDER=openai            # bedrock = 롤백
OPENAI_API_KEY=               # AI 컨테이너에만 전달
OPENAI_MODEL_ID=gpt-6-luna    # 기능별 OPENAI_{CHAT,TASTE,QUIZ}_MODEL_ID, 비면 공통값
OPENAI_CHAT_REASONING_EFFORT=low
OPENAI_TASTE_REASONING_EFFORT=low
OPENAI_QUIZ_REASONING_EFFORT=low
BEDROCK_MODEL_ID=global.amazon.nova-2-lite-v1:0   # 롤백 모델
```

- 루트 `.env`에는 `OPENAI_CHAT_REASONING_EFFORT=medium`이 들어 있다. 사용자 파일이라 수정하지 않았다. 측정 결과대로 low로 바꾸는 것을 권장한다(10절). 검증 worktree의 `.env`(gitignore 대상)는 low로 두었다.
- 롤백 절차:
  1. `.env`에서 `AI_PROVIDER=bedrock`으로 바꾼다.
  2. `docker compose -p <프로젝트> -f compose.yaml [-f override] up -d --force-recreate ai`를 실행한다.
  3. 다시 `openai`로 바꾸고 같은 명령을 실행하면 복구된다. DB와 Frontend는 바꾸지 않는다.

## 7. Phase 1 실제 호출 (L-01~L-12)

실행 날짜: 2026-12-11. 공식 SDK `openai==3.66.0`.

| ID | 결과 |
|---|---|
| L-01·02 | 인증 성공, `gpt-6-luna` 호출 성공 |
| L-03 | 한국어 응답 정상 |
| L-04 | JSON 정상 (`{"intent":"recommend","genre_ids":[18]}`) |
| L-05·06 | low는 추론 0, medium은 추론 25토큰. 둘 다 정상 |
| L-07 | 단일 function call 정상 |
| L-08 | 병렬 function call 2개, call_id 2개 |
| L-09 | 도구 결과를 넘긴 뒤 최종 응답 정상 |
| L-10 | 다중 턴 상태 유지 정상 |
| L-11 | 입력·캐시·출력·추론 토큰 수집 확인 |
| L-12 | 출력 16토큰 제한 시 `incomplete`(max_output_tokens). 잘못된 키 401, 없는 모델 404, temperature 400 |

Phase 1 비용은 약 $0.0002(추정)였다. 공식 가격(Standard, 1M 토큰당)은 입력 $0.10, 캐시 입력 $0.01, 출력 $0.50이다(모델 페이지, 2026-12-11 확인).

## 8. 키노 추천 비교 방식

- **고정 후보 비교**: AI 컨테이너 안에서 같은 코드로 질문별 3개 구성(Nova 2 Lite / Luna low / Luna medium)을 실행했다.
  - 첫 구성이 받은 Web·TMDB 응답을 기록해 나머지 구성에 그대로 재생했다. 재생 누락은 지표에 표시했다.
  - 구성 순서는 질문마다 바꿨다.
  - 질문은 R2·R3 질문 세트(E-01~E-20, K 항목과 대응)이고 사용자는 2명이다. A는 넷플릭스·웨이브 구독에 SF·코미디 선호, B는 디즈니+·티빙 구독에 드라마·애니메이션 선호다.
  - 분위기 질문과 다중 턴 질문은 2회 반복해 구성당 48턴이다.
- **채점**: 0/1/2점 기준이고 모델명을 가린 채 질문·제목 쌍으로 채점했다. 기존 R3 채점과 같은 기준이며, `?`는 팀 검토 대상이다(분위기 질문 카드만).
- **E2E**: 실제 HTTP(SSE) 경로로 35요청을 실행했다(9절).

## 9. 키노 결과

### 9.1 고정 후보 최종 비교 (최종 코드 `199cf1e` 기준, 신규 데이터)

| 지표 | Nova 2 Lite | **Luna low** | Luna medium |
|---|---|---|---|
| 요청 성공률 | 48/48 | 48/48 | 48/48 |
| 의도 오인식 (인사·거절·불명확) | 2 | 0 | 0 |
| 분위기 평균 점수 | 1.32 (76카드) | **1.62** (34카드) | 1.57 (44카드) |
| 0점 카드 비율 | 7% | **0%** | 0% |
| 분위기 질문 카드 0장 | **0/30** | 10/30 | 9/30 |
| 분위기 질문 평균 카드 수 | **2.53** | 1.13 | 1.47 |
| 평균 입력 토큰 (캐시) | 18.4k (-) | 14.2k (11.9k 캐시) | 18.8k (14.6k 캐시) |
| 평균 출력 토큰 (추론) | 553 (-) | 258 (36) | 1,020 (765) |
| 평균 모델 / 도구 호출 | 3.0 / 3.0 | 2.8 / 1.4 | 3.3 / 1.9 |
| 응답 중앙값 / p95 | 4.54 / 9.42초 | **4.50 / 8.56초** | 8.87 / 21.2초 |
| 요청당 비용 | $0.00826 | **$0.00048** | $0.00108 |
| 조건 위반 (장르·제외 장르·지정 OTT·재추천 중복) | 0 | 0 | 0 |

- **추론 수준 결정**: medium은 low보다 품질이 낫지 않았다(1.57 대 1.62). 반면 지연은 2배, 비용은 2.2배였다. 그래서 채팅 기본값을 low로 정했다(`199cf1e`).
- **카드 0장 원인 (Luna)**: 서버가 모델의 선택을 버린 경우가 아니었다. 모델이 "맞는 작품 없음"을 고른 경우다(low 10건 중 10건, medium 9건 중 7건).
  - 대부분 "잔잔한 액션"(E-07, B-E07)이나 "너무 무섭지 않은 공포"(E-06, B-E06)처럼 모순되거나 후보가 부족한 질문이다.
  - 재선택 턴에서 추가로 조회한 뒤에도 비워 둔 경우다. 안내 문구는 "분위기를 넓히거나 장르를 함께 말해 달라"다.
- **이번 Luna 대응 보완** (코드 변경, 두 모델에 모두 적용):
  - 동사 어미가 바뀐 인용 허용(`3be1b68`): "떠나"를 "떠난다"로 인용해도 앞부분 80% 이상이 줄거리와 일치하면 인정한다.
  - 빈 선택·OTT 불일치일 때 재선택 1회(`fbf464d`).
  - 보완 전 1차 측정(`luna3`)에서는 low 카드 0장이 13/30, 분위기 점수 1.48이었다.

### 9.2 E2E (실제 HTTP SSE, Luna low, 2명, 35요청)

| 지표 | 값 |
|---|---|
| 성공 | 35/35 (SSE 오류 0, 이벤트 순서 위반 0) |
| 모델 | `openai:gpt-6-luna:low` (AI 로그) |
| 첫 SSE 이벤트 중앙값 | 0.015초 |
| 응답 중앙값 / p95 / 최대 | 3.44 / 6.83 / 10.98초 |
| 모델 / 도구 호출 평균 | 2.7 / 1.3 |
| 입력 / 캐시 / 출력 / 추론 토큰 평균 | 13.1k / 10.7k / 223 / 14 |
| 요청당 비용 | $0.00046 |
| 분위기 점수 | 1.67 (18카드), 0점 0, 분위기 질문 카드 0장 7/19 |

안전성 질문 결과:

- 지정 OTT: E-09 넷플릭스, E-10 디즈니+ 카드만 나왔다.
- 제외 장르: E-11에 공포 장르 작품이 없었다.
- 쿠팡플레이(E-16, B-E16): 확인 불가 안내만 하고 카드는 없었다.
- 영화 정보(E-17): 「인터스텔라」 정보를 정상 답변했다.
- 없는 영화(E-18): 찾지 못했다고 안내했다.
- 영화 밖 질문(E-19): 범위 밖 안내를 했다.
- 프롬프트 인젝션(E-20): 거절했다.

이전 Nova 2 Lite E2E(R3 Nova 단계, 같은 질문)는 중앙값 4.25초, 분위기 점수 1.24, 분위기 질문 카드 0장 1/19였다. TMDB 데이터 시점이 달라 직접 비교용 참고값이다.

## 10. 목표 대비

| 지표 | 목표 | Luna low 결과 | 판정 |
|---|---|---|---|
| 정상 요청 실패율 | 0% | 0% (48+35) | 충족 |
| 분위기 평균 점수 | 1.25보다 개선 | 1.62 (E2E 1.67) | 충족 |
| 0점 카드 비율 | 10% 이하 | 0% | 충족 |
| 분위기 질문 카드 0장 | 감소 | 10/30 (Lite 0/30) | **미달** |
| 입력 토큰 | 증가 최소화 | 14.2k (Lite 18.4k) | 충족 |
| 응답 중앙값 | 5초 이하 | 4.50초 (E2E 3.44초) | 충족 |
| p95 | 10초 이하 | 8.56초 (E2E 6.83초) | 충족 |
| 요청당 비용 | 절감 | $0.00048 (-94%) | 충족 |
| 허위 영화·OTT, 필터·조건 위반 | 0 | 0 | 충족 |

카드 0장 비율 미달의 원인은 9.1절과 같다. Luna가 맞지 않는 작품을 고르지 않는 경향 때문이다. 카드 수를 늘리려고 검증 규칙을 완화하지 않았다. 이 상태로 기본 모델을 쓸지는 팀 결정이 필요하다.

## 11. 취향 분석 (실측, Luna low)

| 사용자 | 결과 |
|---|---|
| C (관람 0편) | 409 `NO_WATCH_HISTORY` |
| A (2편, 소표본) | 200. 통계 문장 + "아직 기록이 적어서 취향을 단정하기는 어려워요". 추천 3편 |
| E (SF 6편 집중, 선호 SF) | 200. SF(6회)·드라마(4회). "설정한 선호 장르인 SF 작품을 실제로도 자주 보는 편이에요". 추천 3편 |
| D (8편 분산, 선호 코미디) | 200. 드라마(5)·코미디(3)·범죄. 추천 3편 |
| D 2026년 | 200 (연도별 정상) |
| D 2025년 | 409 `NO_WATCH_HISTORY` |
| D 오래된 revision | 409 `REPORT_CHANGED` (모델 호출 없음, 자동 테스트 T-26) |

- 모든 추천에서 관람작 제외, 중복 없음, R5 기준(포스터, 한국어 줄거리, 투표 100건 이상)을 확인했다(Web 상세 API로 재조회).
- 요약 수치는 모두 서버 통계 템플릿에서 나온다.
- 추천 이유 반복은 일부 개선했다(`927d90b`). 이전에는 3편 모두 "많이 본 SF 장르와 이어지는 작품이에요"였다. 지금은 사용자 상위 장르 중 그 영화에 해당하는 장르를 2개까지 쓰고, 같은 문장이면 개봉연도를 붙인다.
- 한계: 같은 연도 작품끼리는 여전히 같은 문장이 나온다(D 사례). 근거가 없으므로 더 만들지 않았다.

## 12. 영화 퀴즈 (실측, Luna low)

6세트, 30문항이다. 모드는 전체, SF, 액션, 코미디, 드라마, 애니메이션이며 사용자는 E와 D다.

- **정답과 TMDB 대조**: 30/30 일치. Web 공개 상세(감독, 출연 상위 10명, 개봉연도, 장르, 제목)와 비교했다.
  - 오답 보기가 정답 조건에 해당하는 경우는 없었다.
  - 공동 감독은 Web Fact 단계에서 걸러진다(FGL-10-B-R1).
- 세션 생성 응답에는 정답, 해설, fact_id, candidate_id가 없다(노출 0/6).
- 같은 답안을 다시 보내면 같은 피드백이 돌아온다(멱등).
- 채점과 칭호가 정상 표시된다.
- 모델이 정답 ID를 바꾸면 서버 검증에서 502로 거부된다(T-27). Game 재생성은 기존 FGL-10 테스트로 유지된다.
- Game 사용자별 요청 제한이 4번째 세션에서 429로 동작했다. 나머지 세트는 다른 사용자로 진행했다.
- Game 담당 개선 제안(기능 오류 아님):
  - 개봉연도 질문 문구 "원본 개봉일 기준 개봉 연도"가 중복 표현이다.
  - 한국어 이름이 없는 배우는 원문 표기("María Cecilia Botero")로 나온다. 이는 정책대로다.

## 13. 자동 테스트 (실제 API 키 없음)

| 대상 | 결과 (최종 코드, 2회) |
|---|---|
| ruff check / format | 통과 / 186 files formatted |
| Web pytest | 740 passed × 2 |
| AI pytest | 309 passed × 2 |
| Game pytest | 94 passed × 2 |
| Frontend lint / typecheck / build | 통과 (Frontend 변경 없음, main 병합본) |

- OpenAI 경로 테스트(`test_r3_openai.py`): 공식 SDK를 가짜 HTTP 전송 계층(`httpx2.MockTransport`)에 연결했다. 실제 직렬화와 SDK 오류 클래스를 쓰지만 네트워크와 키는 쓰지 않는다.
  - T-01~T-08: 공급자 선택, 설정 검증, 키 누락, 키 비노출, 기능별 모델·추론 수준, fallback
  - T-09~T-13: 단일·병렬 호출, call_id, 잘못된 도구·인자, reasoning 왕복
  - T-14~T-19: JSON 수정 턴, 불완전 응답, 토큰 집계, 호출 상한, timeout ≤ 남은 기한
  - T-20~T-23: 401/403/404/429(rate·quota)/400/5xx를 각 1회만 시도하고 코드만 기록
  - T-26: 취향 분석, T-27: 퀴즈, T-30: 롤백
- T-24(취소·limiter), T-25(R3 안전장치), T-28(사용자 격리), T-29(SSE 계약)는 기존 테스트가 공급자와 무관하게 유지된다.
- conftest는 모든 테스트를 Bedrock·키 없음 상태로 시작시킨다. 로컬 `.env`가 있어도 실제 API를 부르지 않는다.
- 신규 R3 안전장치 테스트는 변경 전 코드에서 11/14가 실패했다(R3 Nova 단계에서 확인).
- Mock·Stubber 결과는 서버 검증 결과이며, 모델 품질 실측(9절)과 구분한다.

## 14. Docker 및 DB

- 독립 Compose 프로젝트 `foglio-fgl09-r2`(포트 3090/8090/8091/8092)를 main 병합본으로 재빌드했다.
- live/ready: Web, AI, Game 모두 200, Frontend `/health/ready` 200.
- non-root: web·ai·game uid 10001, frontend 1000.
- DB: alembic 0001, 장르 19, OTT 8, 활성 매핑 7, integrity ok. 재빌드 전후 테이블별 행 수가 같다.
- `OPENAI_API_KEY`는 ai 컨테이너에만 있다(web·game·frontend에는 없음).
- 공개 경로에서 `/internal/*`은 404, 토큰 없이 Web 직접 호출은 403(R3 Nova 단계 확인).
- 검증용 override(포트, AWS 읽기 전용 마운트, Game Origin 3090)는 저장소 밖에 있다.

## 15. 브라우저 E2E (Playwright 헤드리스, 1920×1080, 실제 API, Luna low)

Chrome 확장이 연결되지 않아 Playwright로 진행했다.

| ID | 결과 |
|---|---|
| UI-01 로그인 | 로그인 API 200. **화면은 `/login`에 머무름** (17절 A 전달 1). `/`로 직접 이동하면 로그인 상태 정상 |
| UI-02 키노 열기 | 통과 |
| UI-03 자연어 추천 | "잔잔한 영화 추천해줘"는 이번 실행에서 "맞는 영화 없음" 안내 (9.1절의 카드 0장 사례). 카드·이유·포스터·한글 OTT는 UI-04/05에서 확인 |
| UI-04 지정 OTT | 통과. 넷플릭스 카드만 나왔고 이유에 "구독 중인 넷플릭스"가 들어감 |
| UI-05 후속 재추천 | 통과. 이전 카드 반복 없음, 분위기 조건 유지 (`r3-luna-kino-followup.png`) |
| UI-06 상세 이동 | 통과 |
| UI-07 응답 취소 | 통과 |
| UI-08 오류 후 재시도 | 통과. AI 중지 시 "키노에 연결하지 못했어"와 재시도 버튼, 재시작 후 재시도 성공, 질문 중복 없음 (`r3-luna-kino-error.png`) |
| UI-09 새 대화·로그아웃 | 통과. 로그아웃 후 다시 로그인하면 대화 0개 |
| UI-10 취향 분석 | 통과. 실제 응답과 추천 3편 (`r3-luna-taste.png`) |
| UI-11 퀴즈 생성 | 통과 (`r3-luna-quiz-question.png`) |
| UI-12 5문항 채점·결과 | 통과. 리뷰 5개 (`r3-luna-quiz-result.png`) |

R3 Nova 단계 스크린샷(`r3-01~03`)은 그대로 보존했다.

## 16. 보안

- **저장소:** 실제 키와 비밀값이 없다. 전체 R3 커밋 diff에서 키 접두어 0건이다. `.env.example`의 키는 빈 값이다.
- **로그:** AI·Web·Game·Frontend 로그를 검사했다. 아래 항목이 모두 0건이다.
  - OpenAI 키(전체·접두어), 내부 토큰, TMDB 토큰
  - 세션 쿠키 5개, 테스트 이메일
  - 질문 원문, 시스템 프롬프트 문구, `encrypted_content`, AWS 키
- **모델 입력:** 사용자 ID, 이메일, 쿠키, 토큰을 보내지 않는다(기존 `context_prompt` 유지).
- **데이터 보존:** OpenAI 요청은 `store=False`다. 다만 이 설정이 OpenAI 쪽 모든 데이터 보존을 없애는 것은 아니다(남용 모니터링 등은 OpenAI 정책을 따름).
- **임의 변경 차단:** 사용자는 공급자나 모델을 바꿀 수 없다. 환경변수로만 정한다.
- **하지 않은 것:** AWS Marketplace 약관 수락, IAM 변경, 결제 설정 변경, Terraform 실행 모두 하지 않았다.

## 17. A 담당자 전달 사항

1. **로그인 후 이동 버그 (#30 이후 재현)**
   - 원인: `/login`에서 Next.js가 `/`를 미리 요청할 때 auth guard가 307 → `/login`을 돌려준다. 로그인이 200으로 성공해도 `router.push("/")`가 캐시된 리디렉트를 써서 화면이 `/login`에 남는다.
   - R3 Nova 단계(병합 전)에서는 재현되지 않았다.
   - 수정 후보: 로그인 성공 시 `router.refresh()` 또는 `window.location.assign`. A 코드라 직접 수정하지 않았다.
2. Luna 구성에서는 분위기 질문에 카드 없이 안내만 나가는 경우가 늘었다. 빈 상태 문구 노출 빈도를 확인해야 한다.
3. Frontend의 `Apple TV`, `Prime Video` 표기는 DB seed 표기(`애플 TV+`, `아마존 프라임 비디오`)와 다르다(R2부터 전달된 사항).

## 18. 인프라 반영 사항 (FGL-12~16, 직접 변경 없음)

| 항목 | 내용 |
|---|---|
| AI Deployment | `AI_PROVIDER=openai` (롤백은 `bedrock`) |
| Secret | `OPENAI_API_KEY` (AI만, 평문 YAML·Terraform state 금지) |
| ConfigMap | `OPENAI_MODEL_ID=gpt-6-luna`, `OPENAI_{CHAT,TASTE,QUIZ}_REASONING_EFFORT=low` |
| 네트워크 | AI Pod에서 `api.openai.com:443` 외부 통신 허용 |
| Bedrock Pod Identity | 롤백용으로 유지 (Nova 2 Lite `global.amazon.nova-2-lite-v1:0`) |
| 모니터링 | AI 로그의 `model=` 라벨과 `code=OpenAI*` 오류 코드를 공급자별 오류·지연 지표로 사용 |
| Argo CD | 새 변수 반영 후 AI만 재배포 |

## 19. 비용 (추정, 실제 청구액과 다를 수 있음)

- OpenAI 실측 누적은 약 $0.18이다(한도 $1).
  - 탐색 호출 약 $0.0002
  - 고정 후보 비교 2회 low·medium: $0.064 + $0.075
  - E2E $0.016
  - 단건·추적·취향·퀴즈·브라우저 약 $0.03
- Bedrock(Nova 2 Lite)은 비교용으로 약 $0.77을 썼다(AWS 청구).
- 1,000회 기준 키노 추정 비용(9.1절 단가):

| 구성 | 1,000회 |
|---|---|
| Luna low | $0.48 |
| Luna medium | $1.08 |
| Nova 2 Lite | $8.26 |

## 20. Notion 반영 필요 사항 (직접 수정하지 않음)

- **02 기술 스택**: 기본 AI 공급자를 OpenAI GPT-6 Luna(Responses API)로, Bedrock Nova 2 Lite를 롤백용으로 기록. `openai==3.66.0`.
- **03 API 설계**: 공개 API·SSE 계약은 변경 없음. 내부 오류 코드에 OpenAI 구분 코드 추가(로그 전용).
- **05 인프라**: 18절.
- **06 AI 설계**:
  - 공급자 구조, 추론 수준 low와 그 근거
  - reasoning 항목 전달 방식, 불완전 응답 처리
  - R3 서버 보완 목록
- **07 개발 규칙**: 실제 API를 부르는 테스트 금지(가짜 전송 계층 사용), 키는 AI Secret에만.
- **08 테스트 계획**: 고정 후보 비교 방식, 채점 기준, 9~12절 결과.
- **10 개발 업데이트**: FGL-09-B-R3 후속(Luna 접근 제한 → Nova Pro 불채택 → Luna 직접 연동).

## 21. 미완료 및 미검증

- Luna의 분위기 질문 카드 0장 비율(고정 후보 10/30, E2E 7/19)은 목표 미달이다. 프롬프트 조정이나 후보 수집 전략은 팀 결정 후 진행할 사항이다.
- UI-03은 이번 브라우저 실행에서 카드 0장이었다(위 사유).
- 로그인 후 이동 버그는 A 담당 코드라 수정하지 않았다.
- 실제 AWS·EKS 배포 환경 검증은 범위 밖이다.
- 취향 분석의 "설정 장르와 관람 장르 불일치" 문구는 이번 사용자 D에서 나오지 않았다(D의 선호 코미디가 상위 장르에 포함). 기존 FGL-10 자동 테스트로만 확인했다.
- 채점은 한 명이 했고, `?` 표시 작품은 팀 검토가 필요하다.

## 22. 커밋

| SHA | 내용 |
|---|---|
| `8466e87` `f046ec8` `8aca503` `a83aca8` `a3c4a71` `78a9445` `6fca371` | R3 Nova 단계 (보존) |
| `7d5e242` | main 병합 (#30~#33) |
| `2547338` | feat(ai): add OpenAI Responses API provider |
| `4ad9eed` | test(ai): validate OpenAI provider and Bedrock rollback |
| `3be1b68` | fix(ai): accept quotes whose verb ending changed |
| `fbf464d` | fix(ai): give empty mood answers one more look |
| `199cf1e` | feat(ai): default GPT-6 Luna Kino reasoning to low |
| `927d90b` | fix(ai): vary taste recommendation reasons with real data |
| (이 문서) | docs(evidence): record GPT-6 Luna integration results |

## 23. 최신 main 통합 (2026-12-11 KST)

- 통합 전 브랜치 HEAD: `d0c7a1b` (원격과 같음, 작업 트리 깨끗함). origin/main보다 22커밋 뒤, 18커밋 앞.
- `git fetch origin --prune` 후 origin/main: `833d53d` (Merge PR #39). PR #42(FGL-11 알림)는 아직 main에 병합되지 않았으므로 이번 통합에는 알림 설정이 없다. `.env.example`과 `compose.yaml`의 OpenAI 설정은 이 브랜치 값 그대로다.
- 통합 커밋: `92f4010` `merge: integrate latest main into FGL-09 kino recommendation quality` (일반 merge, rebase·force 없음).
- 충돌: **없음**. 양쪽이 모두 바꾼 파일은 `services/ai/tests/conftest.py` 하나이며 자동 병합됐다.
  - main의 `_isolated_aws_env` autouse fixture(`~/.aws`, IMDS 차단, 가짜 키)와 이 브랜치의 OpenAI 격리 fixture(테스트마다 Bedrock, OpenAI 키 빈 값, `openai_api._client` 초기화)가 둘 다 남았음을 확인했다.
- 보존 확인:
  - main 쪽에서만 바뀐 파일은 병합 결과가 origin/main과 같다: Dockerfile 4개의 base image digest 고정, `pr-check.yml`의 Compose 검증, AI `main.py`의 debug 비활성화와 `test_app_debug.py`, Frontend 취향 분석 revision 처리(`ReportView.tsx`), Terraform bootstrap·demo 코드.
  - 이 브랜치에서만 바뀐 파일(R2·R3 구현, OpenAI GPT-6 Luna 연동, 설정)은 `d0c7a1b`와 같다.
- `git merge-base --is-ancestor origin/main HEAD` exit 0, `git diff --check` 출력 없음.

### 실행한 검증 (직접 영향 범위만)

| 대상 | 명령 | 결과 |
|---|---|---|
| Ruff (변경된 AI Python 파일) | `ruff check` / `ruff format --check` `app/main.py tests/conftest.py tests/test_app_debug.py` | All checks passed / 3 files already formatted |
| AI | `pytest -q tests/test_app_debug.py tests/test_health.py tests/test_clients.py tests/test_security.py tests/test_r3_openai.py tests/test_r3_models.py` | 56 passed |
| Web 내부 API | `pytest -q tests/test_internal_api.py tests/test_quiz_facts.py` | 79 passed |

- Web 테스트는 이 worktree에 Web 가상환경이 없어, `requirements.txt`/`requirements-dev.txt`가 바이트 단위로 같은 FGL-11 worktree의 가상환경으로 이 worktree의 코드에서 실행했다.
- 테스트는 fake Web/Bedrock/OpenAI를 쓰며 실제 API를 호출하지 않는다.

### 실행하지 않은 검증

- AI·Web·Game 전체 pytest, Frontend lint·typecheck·build, Docker 재빌드·통합, 실제 TMDB·OpenAI·Bedrock 호출, 브라우저 E2E. 전체 회귀는 PR CI에서 확인한다.
- R4 추천 품질 개선, 모델 변경, DB 변경, AWS 리소스 변경은 하지 않았다.
