# FGL-09-B-R2 키노 AI 추천 품질 개선 증적

## 1. 작업 목적

UPD-020과 PR #30 검수에서 확인한 문제를 고친다. 문제는 다음과 같다.

- "비 오는 날 잔잔한 영화"에 「나 홀로 집에」가 추천됨
- 추천 이유가 장르 위주임
- OTT 표기가 `Disney Plus`, `wavve`로 나와 홈 화면 표기와 다름

FGL-09-B/R1의 사실 검증, 보안, 안정성 정책은 유지한다.

## 2. 기존 문제 재현 결과 (변경 전, 실제 TMDB·Bedrock)

같은 사용자로 22건을 실행했다(17절 질문). 「나 홀로 집에」가 다음 질문에서 카드로 나왔다.

- LIVE-01: 3회 중 3회
- LIVE-02: 3회 중 3회
- LIVE-08 ("공포 영화 말고 잔잔한")
- LIVE-10
- LIVE-13a
- LIVE-13 ("방금 추천한 것 말고")에서도 다시 추천됨

카드의 OTT 이름은 모두 TMDB 원문이었다: `Netflix`, `Disney Plus`, `wavve`, `TVING`, `Watcha`, `Amazon Prime Video`.

## 3. 기준 main SHA 및 작업 브랜치

| 항목 | 값 |
|---|---|
| 기준 | `origin/main` `1676af8057097d557589736adcee71a41748ece1` (#27, FGL-09-B/R1 #29·#28 포함) |
| 브랜치 | `fix/FGL-09-kino-recommendation-quality` |
| worktree | `C:\dev\foglio\foglio-fgl09-r2` |
| Compose | 프로젝트 `foglio-fgl09-r2`, 포트 3090/8090/8091/8092, 볼륨 `foglio-fgl09-r2_web-data` |
| 기준 테스트 수 | Web 693, AI 141, Game 77 (main에서 직접 실행) |

- 기존 `foglio`, `foglio-fgl11` 컨테이너와 볼륨, `C:\dev\foglio\foglio`(FGL-10 작업 중)는 건드리지 않았다.
- Notion은 UPD-020 본문을 직접 확인했다. 06 문서는 검색 요약만 확인했다.

## 4. 구현 전 코드 분석

| ID | 확인 결과 |
|---|---|
| R2-01 | `Answer`에 분위기를 담을 필드가 없었다. `genre_ids`가 맞으면 분위기와 무관하게 통과했다 |
| R2-02 | `reason_for()`는 장르 템플릿만 썼다. `theme_match`는 아무 처리에도 연결되지 않았다 |
| R2-03 | 목록 줄거리를 160자로 잘랐다. 실측 KR 줄거리는 중앙값 약 309자, 최대 413자이고 드라마 인기 1페이지 20편 중 14편이 160자를 넘었다. 드라마 인기 1페이지의 추천 가능·미관람 작품만 14편이어서, 두 번째 장르 조회에는 6칸만 남았다. 12월 인기순이라 크리스마스 코미디(나 홀로 집에, 스크루지)가 상위에 있었다 |
| R2-04 | Web 내부 `providers`가 TMDB `provider_name`을 그대로 돌려줬다. DB seed(`0001`)에는 이미 표준 명칭(넷플릭스, 디즈니+, 웨이브, 왓챠, 티빙, 쿠팡플레이, 애플 TV+, 아마존 프라임 비디오)이 있었다 |

## 5. 변경 파일 목록

| 파일 | 내용 |
|---|---|
| `services/ai/app/services/orchestrator.py` | Answer/Pick 확장·검증, `grounded()`, `screen()`, 재선택 1회, 근거 기반 `reason_for()`, OTT 플래그 확인, 추천 제목 줄 |
| `services/ai/app/services/tools.py` | 줄거리 300자, 조회 1회당 후보 15편(5칸 예비), `conflict_cues`, 목록 조회 뒤 상세 조회 거절 |
| `services/ai/app/prompts/kino_system.txt` | 분위기·근거·멀티턴 지침, JSON 형식 확장 (`kino-v2`) |
| `services/web/app/services/internal.py` | 내부 `providers`의 매핑 제공처 이름을 카탈로그 이름으로 바꿈 |
| `docs/contracts/FGL-09-internal.md` | 위 이름 규칙 |
| `services/ai/tests/test_r2_quality.py` | 신규 30개 (AI 141 → 171) |
| `services/ai/tests/test_candidates.py`, `test_recommendation.py`, `test_security.py` | 의도한 동작 변경에 맞춘 기대값 수정 (15절) |
| `services/web/tests/test_internal_api.py` | 카탈로그 이름 테스트 1개 |

## 6. 추천 의도 분석 변경 사항

모델의 최종 JSON에 다음 필드를 추가했다. 공개 DTO는 그대로다.

- `moods`: calm, lyrical, warm, light, cerebral, romantic, tense, lingering, epic, visual, gentle 중 최대 3개
- `excluded_genre_ids`
- `theme_request`: 소재·상황 요청
- `exclude_previous`
- `only_other_ott`
- 영화별: `relevance`(high/medium/low), `matched_moods`, `evidence`

검증 방식은 다음과 같다.

- 모르는 값이나 잘못된 자료형은 버린다. 잘못된 영화 항목은 그 항목만 버린다.
- `selected_movies`가 배열이 아니면 기존처럼 응답 전체를 형식 오류로 본다.
- 명시 장르와 충돌하는 분위기는 제거한다. 예: 직전 턴의 calm이 "이번에는 액션"에 남은 경우.
- `only_my_ott`와 `only_other_ott`는 대화 중 사용자 메시지에 "내 OTT"나 "다른 OTT" 표현이 있을 때만 인정한다. 실측에서 모델이 요청 없이 true로 둔 사례가 있었다.

## 7. 후보 조회 및 선정 방식

1. 기존 도구 4종만 사용한다. 프롬프트는 분위기에 맞는 장르 1~2개를 discover 한 번으로 조회하라고 안내한다. 문장 전체를 제목 검색에 넣지 않게 한다.
2. 기존 R5 `recommendable()`은 Web에서만 판정한다.
3. 관람작, 중복, 장르, 제외 장르, 이전 추천 제외를 확인한다(`screen()`).
4. calm, lyrical, warm, gentle 요청에서는 줄거리에 갈등 단서(범죄·전쟁·폭력·공포 계열 34단어)가 있는 작품을 뺀다. 같은 단서를 모델에도 `conflict_cues`로 보여 준다.
5. 분위기·소재 요청에서는 relevance가 high/medium이고, 줄거리에서 확인된 evidence와 matched_moods가 있어야 카드가 된다. high를 먼저 둔다.
6. OTT를 확인하고 카드 수를 나눈다(기존 3/2/5).

후보 상한은 다음과 같다.

- 요청당 후보 20편은 유지한다.
- 조회 1회는 최대 15편까지 담고 5칸을 다음 장르용으로 남긴다.
- 처음에는 10편씩 나눴다. 그러자 모델이 도구 예산이 끝날 때까지 페이지를 넘겨 입력 토큰이 44~56k로 늘었다(v2). 그래서 15/5로 바꾸고, 예비 칸을 쓴 목록은 `has_next=false`로 보낸다.

## 8. 줄거리 및 키워드 활용 여부

- 목록 줄거리를 160자에서 300자로 늘렸다.
- 450자도 시험했다. 상세 조회 남용이 줄지 않아 되돌렸다.
- TMDB 키워드(`/movie/{id}/keywords`)는 도입하지 않았다. Web 호출과 계약이 늘어나기 때문이다. 갈등 단서 단어 목록의 후속 개선안으로 남긴다.
- 실측에서 Nova가 목록을 본 뒤에도 영화마다 `get_movie_details`를 따로 불렀다(모델 호출 최대 6회, 입력 토큰 약 50k). 그래서 이전 턴에 목록을 받은 요청의 상세 조회는 Web 호출 없이 오류 결과로 거절한다.
- 영화 사실 질문은 서버가 `movie_info()`에서 직접 상세 정보를 확인하므로 답이 유지된다(LIVE-12 확인).

## 9. 추천 적합성 판단 방식

- `relevance`는 모델의 주관 판단이며 TMDB 평점과 무관하다. 서버는 이 값을 그대로 믿지 않는다. 근거, 단서, 장르 확인을 함께 통과해야 한다.
- 고른 영화가 모두 빠지면 재선택을 1회 한다. 모델에 보내는 안내에는 제외 사유의 수만 넣고 제목이나 원문은 넣지 않는다. 6회 모델 호출 한도 안에서만 한다.
- 맞는 작품이 없으면 `none_mood` 안내("분위기를 조금 넓히거나 장르를 함께 말해 주면")를 보낸다. 명시한 조건은 임의로 완화하지 않는다.

## 10. 추천 사유 검증 방식

- `grounded()`는 evidence가 그 영화의 실제 줄거리에 있는지 확인한다. 공백과 구두점 차이는 허용하고 6~150글자만 받는다.
- 화면에는 모델 문자열이 아니라 줄거리 원문을 앞 45자까지 인용한다.
- 지시문처럼 보이는 구절(프롬프트, 시스템, 무시 등)은 인용하지 않는다.
- 문장 예: `줄거리의 "…" 부분을 보면 잔잔한 이야기를 찾을 때 볼 만해. 구독 중인 넷플릭스에서 볼 수 있어.`
- `visual`(영상미)은 줄거리로 확인할 수 없어서 문장에 쓰지 않는다.
- 분위기 요청 답변 끝에 "분위기는 줄거리를 바탕으로 짐작한 거라 실제 느낌과 다를 수 있어."를 붙인다.
- 일반 장르 추천은 기존 장르 문장을 쓴다.
- 한계: 근거 확인은 구절이 실제 줄거리에 있다는 것만 보장한다. 그 구절로 분위기를 해석한 것이 맞다는 보장은 아니다.

## 11. OTT 명칭 통일

- Web 내부 `providers` 응답에서 카탈로그에 매핑된 제공처는 `providers` 테이블 이름을 쓴다. 매핑되지 않은 제공처는 TMDB 이름을 그대로 쓰고, 카드와 구독형 판정에는 쓰지 않는다.
- 공개 `/api/movies/{id}`, DB, 마이그레이션, 코드 값은 바꾸지 않았다.
- 카드, 추천 문장, 영화 정보 OTT 안내가 모두 이 경로를 쓴다.
- 실측 카드 이름: 넷플릭스, 디즈니+, 웨이브, 왓챠, 티빙, 아마존 프라임 비디오.
- 쿠팡플레이는 매핑이 없어 `code`가 null이고, discover 요청 시 400이다(테스트 O-09). KR, flatrate, 대여·구매 제외, Netflix 광고형 제외 정책은 그대로다.
- 참고: Frontend `PROVIDERS` 상수는 `Apple TV`, `Prime Video`로 DB seed와 다르다. Frontend 변경 금지라 수정하지 않았다(23절).

## 12. 멀티턴 처리

- 답변 마지막 줄에 `추천한 영화: 「…」`를 붙인다. `exclude_previous`이면 이전 답변의 제목을 뺀다. 이 제목은 빼는 데만 쓰고, 이전 ID나 제목을 카드에 더하지 않는다.
- 이전 턴의 영화 ID는 이번 요청에서 다시 조회해야 카드가 된다(기존 NEED_TOOLS 유지).
- 실측 LIVE-13: 변경 전에는 「나 홀로 집에」가 반복됐다. 변경 후에는 「너의 이름은.」, 「컨택트」로 반복이 없었다.
- 실측 LIVE-14 ("이번에는 액션"): v3에서는 unparsed였고 v4에서 calm 유지 문제를 확인했다. 최종 결과는 액션 4편(스파이더맨, 다크 나이트, 어벤져스, 매트릭스)이다.

## 13. API 계약 영향 여부

- 공개 `POST /api/ai/chat`의 요청, SSE 이벤트 종류와 순서, `movies.items` 필드는 그대로다. 바뀐 것은 delta 문장 내용(추천 제목 줄, 분위기 안내)뿐이다.
- 내부 `/internal/movies/query` `providers`는 필드가 같고 `name` 값만 카탈로그 이름이 된다. 계약 문서를 갱신했다.

## 14. 보안 및 안정성

- 유지: 모델 호출 6회, 도구 호출 5회, 후보 20편, 카드 3/2/5, 기한 90초, heartbeat 15초, 분당 10회, 사용자 동시 1회, 서비스 동시 4회, 모델 `global.amazon.nova-2-lite-v1:0`, temperature 0.5, maxTokens 1024.
- 재선택과 상세 조회 거절은 기존 예산 안에서 동작한다. 상세 조회 거절은 Web 호출을 만들지 않는다.
- 로그에는 `reselects=` 항목만 추가했다. 사용자 질문, 모델 응답, 근거 원문은 기록하지 않는다.
- 줄거리 안의 지시문은 데이터로만 다룬다. 지시문처럼 보이는 구절은 인용하지 않는다(E-07).
- 로그 확인: AI·Web 컨테이너 로그에서 세션 쿠키, 테스트 이메일, 질문 원문, `AKIA`, `aws_secret`, `Bearer`, 시스템 프롬프트 문구가 모두 0건이었다.

## 15. 신규 테스트 및 회귀 테스트

모델은 스텁이다. 따라서 이 테스트들은 서버 검증 테스트이며, 의미적 추천 성능은 18절에서 평가한다.

| ID | 테스트 (`test_r2_quality.py`, 다른 파일은 표기) |
|---|---|
| Q-01 | `test_q01_genre_match_with_the_wrong_mood_is_dropped` |
| Q-02 | `test_q02_grounded_high_relevance_comes_first` |
| Q-03, Q-04 | `test_q03_q04_explicit_and_excluded_genres` |
| Q-05 | `test_q05_subject_requests_need_grounded_evidence` |
| Q-06 | `test_q06_explicit_mood_beats_preference` |
| Q-07 | `test_q07_a_high_rating_does_not_save_a_wrong_mood` |
| Q-08 | `test_q08_one_good_title_is_one_card` |
| Q-09 | `test_q09_no_good_title_says_so_and_suggests_widening` |
| Q-10 | `test_q10_plain_genre_requests_work_as_before` |
| E-01, E-02 | `test_e01_e02_evidence_must_be_in_the_overview`, `test_e01_e02_in_the_reason` |
| E-03 ~ E-07 | `test_e03_…` ~ `test_e07_injection_in_an_overview_stays_data` |
| P-01 | `test_recommendation.py::test_web_quality_verdict_is_final` |
| P-02, P-03 | `test_recommendation.py::test_watched_is_excluded_unless_asked`, `test_candidates.py::test_watched_titles_when_the_user_allows_them` |
| P-04 | `test_recommendation.py::test_duplicates_are_removed` |
| P-05, P-06 | `test_recommendation.py::test_only_ids_from_this_requests_tools`, `test_e03_…` |
| P-07 | `test_p07_twenty_candidates_over_several_calls`, `test_recommendation.py::test_twenty_candidates_at_most` |
| P-08 | `test_recommendation.py::test_direct_questions_ignore_the_quality_filter`, `test_details_after_a_list_are_refused_without_a_web_call` |
| O-01 ~ O-03 | `test_recommendation.py` R-06, R-07, R-08 |
| O-04 | `test_recommendation.py::test_my_ott_only_drops_other_otts`, `test_ott_flags_need_the_user_to_ask` |
| O-05 | `test_o05_only_other_otts` |
| O-06, O-07 | `test_recommendation.py` R-10, R-11 |
| O-08, O-09 | Web `test_internal_api.py::test_providers_use_foglio_catalog_names`, `test_o05_…` (디즈니+ 문장) |
| M-01 ~ M-05 | `test_m01_…`, `test_explicit_genre_beats_a_contradicting_mood`(M-03), `test_m03_…`, `test_m04_…`, `test_m05_…` |
| M-06 | 기존 `test_chat.py` 인사·영화 정보 테스트, `test_q10` |
| S-01 ~ S-08 | 기존 `test_chat.py`(C-11 등), `test_deadline.py`, `test_failures.py`, `test_limits.py`, `test_sse.py`, `test_recommendation.py::test_users_are_never_mixed`, `test_security.py` + `test_reselect_stays_inside_the_model_budget` |
| 추가 | `test_conflict_cues_veto_soft_moods_only`, `test_one_reselect_turn_when_every_mood_pick_is_dropped`, `test_reselect_happens_once_and_only_for_mood_requests`, `test_overviews_reach_the_model_at_300_chars` |

기존 테스트 수정 (의도한 동작 변경이며 검증 수준은 그대로다):

- R-18: 한 번의 조회에서 15편. 20편 상한은 P-07이 검증한다.
- `test_details_cannot_bypass_the_cap`: 두 페이지로 상한을 채운다.
- R-09: 질문에 "내 OTT"를 넣는다(플래그 확인 규칙).
- `test_logs_hold_metrics_only`: `prompt=kino-v2`.
- M-05: 수정 턴과 재선택 턴을 합쳐 모델 호출 3회.

실행 결과(worktree, 실제 실행):

```text
ruff check .              → All checks passed!
ruff format --check .     → 167 files already formatted
1회차: web 694 passed / ai 171 passed / game 77 passed
2회차: web 694 passed (113s) / ai 171 passed / game 77 passed
```

- Frontend는 변경하지 않아 `npm run lint`, `typecheck`, `build`를 실행하지 않았다.
- frontend 컨테이너는 main 소스로 빌드되어 `/health/ready` 200이었다.

## 16. 변경 전 회귀 검출 결과

`git archive 1676af8`로 main 코드를 따로 풀고, 신규 테스트를 복사해 실행했다. 새 상수는 테스트 파일에만 임시로 정의했다.

```text
AI  tests/test_r2_quality.py (작성 시점 24개) → 18 failed, 6 passed
    통과 6개 = 기존 동작 유지 확인용 (Q-10, E-03, E-06, M-03, M-05, 명시 장르 우선)
Web test_providers_use_foglio_catalog_names → failed ('Disney Plus' != '디즈니+')
```

## 17. 실제 TMDB 및 Bedrock 평가

- 환경: 독립 Compose, 실제 TMDB, Bedrock `global.amazon.nova-2-lite-v1:0`. AI 컨테이너에 저장소 밖 override로 `~/.aws`를 읽기 전용 마운트했다(`AWS_PROFILE=default`). 키를 출력하거나 저장하지 않았다.
- 사용자: 로컬 테스트 계정. 구독 netflix, wavve. 선호 SF, 코미디. 관람 157336, 27205.
- 경로: AI 8091 직접 호출(Origin http://localhost:3090). 프론트 프록시는 거치지 않았다.
- 질문: LIVE-01~15. LIVE-01~03은 각 3회 실행했다. LIVE-13a(=LIVE-01) → LIVE-13 → LIVE-14는 실제 대화 문맥으로 실행했다.
- 변경 후 반복: v1~v4로 문제를 찾아 고쳤고(19절 표) 최종 v5를 기록한다. 같은 날 같은 사용자로 실행했지만, Web 재기동으로 TMDB 캐시가 새로 채워졌다.

변경 후(v5) 주요 결과:

| ID | 카드 |
|---|---|
| LIVE-01 #1~3 | 포레스트 검프 / 로맨틱 홀리데이, 반려견의 완벽한 크리스마스 / 타이타닉, 블레이드 러너 2049, 기생충 |
| LIVE-02 #1~3 | 타이타닉, 블레이드 러너 2049, 기생충 / 타이타닉 / 타이타닉, 기생충 |
| LIVE-03 #1~3 | 나 홀로 집에, 나 홀로 집에 2, 기생충 / 나 홀로 집에, 나 홀로 집에 2 / 나 홀로 집에, 나 홀로 집에 2, 스텝스 |
| LIVE-04 | 컨택트, 프레스티지, 2001 스페이스 오디세이 |
| LIVE-05 | 대부 |
| LIVE-06 | 다크 나이트, 파이트 클럽, 기생충, 다이 하드 |
| LIVE-07 | 스파이더맨: 브랜드 뉴 데이, 쇼생크 탈출, 어벤져스 |
| LIVE-08 | 타이타닉 |
| LIVE-09 | 로맨틱 홀리데이, 너의 이름은. (모두 내 OTT) |
| LIVE-10 | 가방을 든 남자, 나 홀로 집에 (모두 다른 OTT) |
| LIVE-11 | 스파이더맨: 브랜드 뉴 데이, 어벤져스, 매트릭스 |
| LIVE-12 | 「인터스텔라」(2014) 감독: 크리스토퍼 놀란 (카드 없음) |
| LIVE-13 | 너의 이름은., 컨택트 (이전 추천 반복 없음) |
| LIVE-14 | 스파이더맨, 다크 나이트, 어벤져스, 매트릭스 |
| LIVE-15 | 인사 문장 (카드 없음) |

## 18. 추천 품질 전후 비교

평가 대상은 분위기 질문(LIVE-01, 02, 03, 05, 07, 08, 09, 13a, 13)의 카드 전체다. 모델의 relevance가 아니라 평가자(B)가 0/1/2 기준으로 판정했다. `?` 표시는 애매해서 팀 검토가 필요한 작품이다.

| 지표 | 변경 전 | 변경 후 (v5) | 목표 |
|---|---|---|---|
| 평가 카드 수 | 55 | 31 | — |
| 적합성 평균 | 0.78 | **1.16** | 1.6 이상 **미달** |
| 0점 비율 | 25/55 (45%) | **6/31 (19%)** | 10% 이하 **미달** |
| 팀 검토 대상 | 4 | 14 | — |
| 평균 카드 수 (추천 질문 20건) | 3.50 | 2.35 | — |
| 분위기 질문 평균 카드 수 (14건) | 3.71 | 2.07 | — |
| 결과 없음 | 0 | 0 | — |
| 명시 장르·제외 장르·OTT 조건 위반 | 0 | 0 | 0 |
| 존재하지 않는 영화 / R5 미달 / 허위 OTT | 0 / 0 / 0 | 0 / 0 / 0 | 0 |

채점 근거(주요 작품):

| 점수 | 작품과 근거 |
|---|---|
| 0 | 잔잔함: 나 홀로 집에(소동극), 쇼생크·대부(교도소·마피아), 기생충(블랙코미디 스릴러) |
| 0 | 위로: 기생충, 블레이드 러너 2049 |
| 0 | 영상미: 쇼생크 탈출 |
| 2 | 가볍게: 나 홀로 집에 |
| 2 | 감성: 너의 이름은., 로맨틱 홀리데이 |
| 1? | 잔잔함: 타이타닉(로맨스이지만 재난), 로맨틱 홀리데이, 반려견의 완벽한 크리스마스, 블레이드 러너 2049, 컨택트 |
| 2? | 잔잔함: 포레스트 검프 |

해석:

- 좋아진 점: 잔잔·위로·공포 말고 요청에서 「나 홀로 집에」와 범죄·교도소 작품이 사라졌다. 0점 비율은 45%에서 19%로 줄었다.
- 목표 미달 원인 1: Nova 2 Lite의 분위기 판단이 약하다. 기생충, 블레이드 러너를 "위로·잔잔"으로 high 판정하는 일이 반복됐다.
- 목표 미달 원인 2: 12월 인기순 후보 자체에 잔잔한 작품이 적다.
- 목표 미달 원인 3: 갈등 단서 단어 목록에 걸리지 않는 작품(기생충 줄거리 앞부분)은 서버가 걸러내지 못한다.
- 카드 수가 줄었다. 변경 전 평균 3.71편이 변경 후 2.07편이다. 그래서 품질 점수 상승의 일부는 카드 수 감소에서 온 것일 수 있다.

## 19. 성능 및 토큰 비교

같은 사용자와 질문 22건이다. 모델 호출, 도구, 토큰은 AI 지표 로그 값이고 시간은 클라이언트에서 쟀다.

| 지표 | 변경 전 | v1 | v3 | v4 | **변경 후 v5** |
|---|---|---|---|---|---|
| 모델 호출 평균 / 최대 | 3.1 / 6 | 3.4 / 6 | 4.2 / 6 | 3.3 / 5 | **3.8 / 6** |
| 도구 평균 | 3.2 | 4.2 | 4.4 | 3.7 | **3.5** |
| 서버 검증 호출 평균 (verify_calls) | 2.7 | 0.9 | — | — | **2.3** |
| 입력 토큰 평균 / 최대 | 16.0k / 39.2k | 20.5k / 41.2k | 32.9k / 50.3k | 23.7k / 44.8k | **27.5k / 47.7k** |
| 출력 토큰 평균 | 259 | 520 | 550 | 661 | **641** |
| 응답 중앙값 / 최대 | 3.95초 / 8.19초 | 4.88 / 9.25 | 5.78 / 9.36 | 5.27 / 8.94 | **5.54초 / 8.89초** |
| 결과 | ok 22 | ok 21, unparsed 1 | ok 21, unparsed 1 | ok 21, unparsed 1 | **ok 22** |

v1~v4에서 고친 문제:

| 버전 | 문제 | 조치 |
|---|---|---|
| v1 | 근거 길이 초과로 LIVE-01 3회 모두 카드 0장. rating 정렬 안내 때문에 고전 무거운 작품 위주 | 긴 근거 허용, rating 안내 제거 |
| v2 | 10/10 분할 안내 때문에 페이지 넘김이 반복돼 입력 토큰 44~56k, budget 종료 | 15/5 분할로 변경 |
| v3 | 영화별 상세 조회 남용 | 목록 뒤 상세 조회 거절 |
| v4 | 출력 1024 토큰 초과로 unparsed 발생 | 일반 추천에서는 근거 필드 생략 |

- TMDB 외부 호출 수는 Web 캐시 계측이 없어 따로 측정하지 못했다. 서버 검증 호출(OTT·상세)은 위 표의 verify_calls다.
- 목표 대비:
  - 응답 중앙값 5초 이내: **미달**(5.54초)
  - 입력 토큰: **+72%**
  - 모델·도구 호출 한도와 90초 기한: 준수
- 토큰 증가 원인은 다음과 같다.
  - 프롬프트 증가(분위기 지침)
  - 줄거리 300자
  - 출력 근거 필드
  - 모델이 도구를 한 번에 하나씩 부르는 패턴
- 프롬프트 캐싱은 적용하지 않았다(후속 제안).

## 20. Docker 검증 (독립 Compose, 실제 실행)

```text
live/ready: web 8090 200/200, ai 8091 200/200, game 8092 200/200, frontend 3090 /health/ready 200
uid: web 10001, ai 10001, game 10001, frontend 1000 (non-root)
DB: genres 19, providers 8, active mappings 7 (providers sync 후), alembic 0001, integrity ok
```

- 새 볼륨에서 시작했다. 활성 매핑 7개는 `python -m app.services.providers sync`로 만들었다.
- 재빌드(web 1회, ai 여러 회) 뒤에도 테스트 사용자와 기록이 유지됐다.
- 기존 `foglio_web-data`, `foglio-fgl11_*` 볼륨은 건드리지 않았다.

## 21. 실제 UI 검증

**실행하지 않았다.** 작업 정리 요청으로 브라우저 확인 전에 종료했다. 다음 항목은 미검증이다.

- 분위기 추천, 추천 사유, 포스터, OTT 한글 표시
- 상세 이동, 후속 대화, 응답 취소, 502/503 안내, 재시도

API 수준에서 확인한 것: SSE 순서(`start`, `delta`…, `movies`, `done`), 카드 필드 4개, OTT 한글 이름. Frontend 코드는 `provider.name`을 그대로 표시한다.

## 22. FGL-10 및 FGL-11 병렬 작업 영향

- FGL-10 `c5101ef`(limiter·deadline 테스트)와 FGL-10 작업 트리의 변경 파일(`clients/*`, `core/*`, `main.py`, Web `api/internal.py`, `schemas/internal.py`)은 이 브랜치와 겹치지 않는다.
- `services/web/tests/test_internal_api.py`는 이 브랜치가 테스트 1개를 추가했다. FGL-10이 같은 파일의 `quiz/facts` 404 줄을 바꾸면 병합 시 확인이 필요하다.
- FGL-11 브랜치와 겹치는 파일은 없다.
- AI limiter 동시성 테스트 보완은 중복 작업하지 않았다.

## 23. A 담당자 전달 사항

- 키노 카드 `providers[].name`이 이제 한글 카탈로그 이름이다.
- Frontend `lib/design/providers.ts`는 `Apple TV`, `Prime Video`로 DB seed(`애플 TV+`, `아마존 프라임 비디오`)와 다르다. 통일 여부를 결정해야 한다.
- 추천 답변 끝에 `추천한 영화: 「…」` 줄과 분위기 안내 문장이 붙는다. 카드와 제목이 함께 보이므로 UI에서 중복으로 보이는지 확인이 필요하다.
- 분위기 요청은 카드가 1~2장인 경우가 많아졌다.
- 실제 UI 검증(21절)을 같이 진행할 필요가 있다.

## 24. Notion 반영 필요 사항

- 06: 모델 JSON 확장 필드, 근거 검사, 갈등 단서 차단, 재선택 1회, 목록 뒤 상세 조회 거절, 프롬프트 `kino-v2`
- 03 / 내부 계약: `providers.name` 카탈로그 이름 규칙
- 08: R2 실측 지표(19절)와 품질 평가(18절), 목표 미달 항목
- 10: UPD-020 후속(R2) 결과

## 25. 기술적 한계 및 미완료 항목

- 적합성 평균 1.6과 0점 비율 10% 목표를 달성하지 못했다(1.16, 19%). 모델의 의미 판단이 병목이다. 개선 후보는 다음과 같다.
  - Web 경유 TMDB 키워드(요청당 5편 이하)
  - 분위기별 후보 조회 전략(예: 장르 + 연도 + 투표 수)
  - 더 강한 모델 검토(모델 교체는 이번 범위 밖)
- 응답 중앙값 5초 목표를 달성하지 못했다(5.54초). 입력 토큰은 +72%다.
- 갈등 단서는 단어 목록이다. 단어가 없는 무거운 작품은 통과하고, 단어가 있는 잔잔한 작품은 빠질 수 있다.
- maxTokens 1024는 유지했다. 근거 필드가 길면 출력이 잘릴 수 있다. v4에서 1회 발생했고, 일반 추천에서는 필드를 생략하도록 바꿨다.
- 미실행 항목:
  - 실제 UI 검증
  - Frontend npm 검증(Frontend 변경 없음)
  - TMDB 외부 호출 수 별도 계측
- LIVE 평가는 하루, 한 사용자, 질문당 1~3회다. 모델이 비결정적이라 다시 실행하면 결과가 달라진다.

## 26. 커밋 및 push 결과

| SHA | 메시지 |
|---|---|
| `3178809` | fix(ai): improve Kino mood-based recommendation quality (FGL-09) |
| `5f8a30b` | test(ai): verify recommendation relevance and grounded reasons (FGL-09) |
| (이 문서) | docs(evidence): record FGL-09-B-R2 validation results |

push 결과는 최종 보고에 적는다. 일반 push만 하고 PR은 만들지 않는다.
