# FGL-09 키노 채팅 계약

## 1. 기준

- [노션 03 API 상세 설계 8절](https://www.notion.so/431830794ccf8152b4a7fd60993451bb), 2026-12-10 조회.
- [노션 06 키노 AI 프롬프트 및 도구 호출 설계 3절, 6절](https://www.notion.so/431830794ccf81bf8467c386fd12c296).
- 영화는 노션 03의 `MovieSummary`, 제공 서비스는 `ProviderAvailability`를 그대로 사용한다.

## 2. 요청과 스트림

`POST /api/ai/chat`, 같은 출처 쿠키, `Content-Type: application/json`, `Accept: text/event-stream`, `cache: no-store`.

```json
{"messages":[{"role":"user","content":"오늘 볼 영화 추천해줘"}],"locale":"ko-KR"}
```

`messages`는 user/assistant만 허용하며 마지막은 user다. 최근 최대 20개, 각 content 1~2000자, 합계 12000자 이하로 제한한다. 완료된 대화만 과거 문맥으로 전달하고 오래된 쌍부터 제외한다.

| event | data |
| --- | --- |
| start | `{"request_id":"req-abc"}` |
| delta | `{"text":"추천할 영화를 찾았어."}` |
| movies | `{"items":[{"movie":{},"providers":[],"reason":"추천 이유","category":"general"}]}` |
| done | `{"finish_reason":"stop"}` |
| error | `{"code":"AI_UNAVAILABLE","message":"잠시 후 다시 시도해 줘.","retryable":true}` |

각 data는 단일 JSON이며 빈 줄로 이벤트를 구분한다. heartbeat는 15초 주석, 전체 생성 기한은 90초다. `movies`는 선택 사항이다. `category`는 `my_ott`, `other_ott`, `general`, `elsewhere` 중 하나다. `elsewhere`(FGL-16-B)는 인물 검색으로 찾은 작품이 국내 구독 OTT에 하나도 없을 때만 쓰며, 이유 문장 끝에 대여·구매처나 국내 OTT 없음을 적는다. 구독 추천 최대 3개와 다른 OTT 최대 2개, 일반 추천 최대 5개, `elsewhere` 최대 5개이며 영화 ID 중복은 제거한다. 상세 링크는 `/movies/{movie.id}`로 만든다.

HTTP 시작 전 실패는 공통 `error.code`, `error.message` JSON이다. SSE 시작 후 error는 done 없이 종료한다. 중간 EOF나 비정상 이벤트도 미완성 응답으로 표시하며 재시도 시 해당 질문을 중복 추가하지 않는다.

## 3. 수명과 검증용 응답

대화는 컴포넌트 메모리에만 유지한다. 닫으면 생성을 취소하고 대화는 유지한다. 새 대화, 로그아웃, 화면 언마운트는 진행 요청을 취소한다. 새로고침과 로그아웃은 대화를 폐기한다. 취소되거나 실패한 답변은 다음 요청 문맥에서 제외한다.

`?kino_mock=1`은 운영 빌드에서도 명시적으로 선택할 수 있다. 선택하지 않은 운영 빌드는 실제 API만 사용한다. 개발 모드에서만 404, 502, 503 또는 네트워크 실패 시 검증용 스트림으로 전환한다. 검증용 구현은 `frontend/lib/api/mock/kino.ts`에 분리한다. 영화와 OTT 정보는 예시이며 실제 구독 가능 여부를 증명하지 않는다.
