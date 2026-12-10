# FGL-07-A-R1 관람, 별점, 티켓, 보고 싶은 목록 실제 API 연결 검증

## 1. 변경 범위

상세의 봤어요, 북마크, 별점과 아카이브, 티켓 컬렉션(티켓형, 포스터형), 보고 싶은 목록을 브라우저 저장소 기반 mock에서 Web API `/api/me/watched`, `/api/me/watchlist`로 바꿨다. 홈 인기 캐러셀의 북마크도 같은 API를 쓴다. 기록이 바뀌면 상세, 홈, 보고 싶은 목록, 아카이브, 컬렉션이 같은 버전 신호를 받아 다시 조회한다. 기존 화면의 레이아웃과 CSS 치수는 바꾸지 않았다.

보고 싶은 목록(WF-15)은 자리표시 화면만 있었으므로 티켓 컬렉션과 같은 머리말, 버튼, 정렬 상자, 포스터 카드 스타일을 재사용해 새로 구성했다. 이 화면은 Figma 프레임과의 위치 대조를 아직 하지 않았다.

### 1-1. 변경 파일

- `frontend/lib/api/records.ts` (신규): 관람, 별점, 관심 API 클라이언트와 재조회 신호
- `frontend/lib/types/archive.ts`: `WatchlistItem`, `WatchlistPage`, `WatchlistQuery` 추가
- `frontend/lib/api/movies.ts`: 상세 조회에 취소 신호 전달
- `frontend/lib/api/mock/archive.ts` (삭제)
- `frontend/components/archive/useWatched.ts`: 실제 목록 조회, `useRecordsVersion`
- `frontend/components/archive/ArchiveView.tsx`, `CollectionView.tsx`: mock 상태 제거, 저장 직후 별점 표시
- `frontend/components/archive/WatchlistView.tsx` (신규), `frontend/app/(main)/mypage/watchlist/page.tsx`
- `frontend/components/rating/useRatingDraft.ts`, `StarRatingModal.tsx`, `StampRatingModal.tsx`
- `frontend/components/movie/MovieDetailView.tsx`, `frontend/app/(main)/movies/[id]/page.tsx`
- `frontend/components/home/PopularCarousel.tsx`, `useHomeSection.ts`
- `frontend/app/(main)/mypage/archive/page.tsx`: 주석만 수정

### 1-2. 계약 적용 방식

- PUT(`/watched/{id}`, `/watched/{id}/rating`, `/watchlist/{id}`)은 200 `MovieRecord`를 받아 화면 값을 바꾼다. DELETE는 204이므로 본문을 읽지 않는다(`apiRequest`가 204에서 바로 반환).
- 별점 등록, 수정은 `{"rating": 4.5}`처럼 JSON 숫자만 보낸다. 지우기는 `DELETE /watched/{id}/rating`만 쓰고 0이나 null은 보내지 않는다.
- 상세 응답에는 티켓 번호와 관람일이 없으므로, 이미 본 영화에 새로 들어오면 `GET /api/me/watched`에서 해당 기록을 찾아 표시한다. 봤어요 직후에는 PUT 응답 값을 그대로 쓴다.
- 서버 페이지 크기 상한이 50이라 아카이브와 컬렉션은 `page_size=50`으로 `has_next`가 끝날 때까지 이어 받는다.
- 409 `WATCH_REQUIRED`, `ALREADY_WATCHED`는 이유를 안내한 뒤 최신 기록을 다시 조회한다.

## 2. 실행 명령과 결과

| 명령 | 결과 |
|---|---|
| `cd frontend && npm ci` | 성공, `found 0 vulnerabilities` |
| `npm run lint` | `eslint` 종료 코드 0, 경고 없음 |
| `npm run typecheck` | `next typegen && tsc --noEmit` 종료 코드 0 |
| `npm run build` | 종료 코드 0, `/mypage/watchlist`, `/mypage/archive`, `/mypage/archive/collection` 정적, `/movies/[id]` 부분 사전 렌더링 |
| `MAIL_PROVIDER=mock MOCK_MAIL_DIR=/tmp/foglio-mail docker compose --env-file <루트 .env> -p fogliorec up --build -d` | web, ai, game Healthy, frontend Started |
| `docker compose -p fogliorec exec -T web python -m app.services.providers sync` | `updated: apple_tv, disney_plus, netflix, prime_video, tving, watcha, wavve` |
| web, ai, game `/api/health/live`, `/api/health/ready` | 6개 모두 HTTP 200, frontend `/` HTTP 200 |

검증 계정은 `:3000`을 거쳐 OTP 발송, 메일 파일의 6자리 코드 확인, 가입(HTTP 201), 온보딩 완료(HTTP 200, `netflix`, `disney_plus`, 장르 878, 18) 순서로 만들었다. 로그인은 화면의 로그인 폼으로 했다.

## 3. 실제 브라우저 E2E

Playwright로 1920x1080 창에서 실행했다. 요청 기록은 브라우저 네트워크 응답에서 읽은 값이다. 19, 20번만 응답을 Playwright route로 바꿔 503과 부분 실패를 재현했고, 나머지는 모두 실제 Web API 응답이다.

| 순서 | 동작 | 요청과 응답 | 화면 결과 | 캡처 |
|---|---|---|---|---|
| 1 | 기생충(496243) 상세에서 봤어요 | `PUT /api/me/watched/496243` 200, `ticket_number:"000001"`, `watched_date:"2026-12-10"` | 봤어요 눌림, `2026.12.10 관람, 티켓 No.000001` | `01-detail-watched.jpg` |
| 2 | 새로고침 후 상세 | 상세 응답에 없는 티켓 정보를 `GET /api/me/watched`로 조회 | 같은 티켓 번호와 날짜 유지 | - |
| 3 | 상세 별점 4.5 저장 | `PUT .../rating` 본문 `{"rating":4.5}` 200, 이어서 `GET /api/movies/496243` | 버튼 `4.5 / 5.0` | `02-detail-rating-modal.jpg`, `03-detail-rated.jpg` |
| 4 | 아카이브 | `GET /api/me/watched?sort=recent&page=1&page_size=50` 200 | `총 1장 소장`, `NO. 000001`, DATE `2026.12.10` | `04-archive.jpg` |
| 5 | 컬렉션 티켓형, 포스터형 | 같은 API | 부제 `내가 감상한 작품 1편`, 티켓 도장 4.5, 포스터 카드 4.5 | `05-collection-ticket.jpg`, `06-collection-poster.jpg` |
| 6 | 포스터형에서 별점 지우기 | 이 단계는 요청 기록을 남기지 못함(같은 지우기 경로의 DELETE 204는 8번에서 확인) | 카드 `별점 등록` | `07-poster-cleared.jpg` |
| 7 | 티켓형 도장 3.5 입력 | `PUT .../rating` 본문 `{"rating":3.5}` 200, 이어서 목록 재조회 | 성공 응답 뒤 도장 표시, 포스터형도 3.5 | `08-stamp-modal.jpg`, `09-ticket-stamped.jpg` |
| 8 | 도장 입력을 비우고 저장 | `DELETE /api/me/watched/496243/rating` 204 | 도장 사라짐 | - |
| 9 | 인터스텔라(157336) 북마크 | `PUT /api/me/watchlist/157336` 200 | 북마크 눌림 | `10-detail-bookmarked.jpg` |
| 10 | 보고 싶은 목록 | `GET /api/me/watchlist?scope=all&sort=recent&page=1&page_size=50` 200 | `담아 둔 작품 1편`, OTT 로고(Netflix 내 구독, wavve 등) | `11-watchlist.jpg` |
| 11 | 내 OTT 범위 | `GET ...scope=my_ott...` 200 | `담아 둔 작품 1편` | `12-watchlist-my-ott.jpg` |
| 12 | 북마크한 157336 봤어요 | `PUT /api/me/watched/157336` 200, `bookmarked:false`, `ticket_number:"000002"` | 북마크 버튼 비활성, 목록 `0편` | `13-detail-watched-unbookmarked.jpg` |
| 13 | 인셉션(27205) 화면이 미관람일 때 다른 요청으로 관람 처리 후 북마크 | `PUT /api/me/watchlist/27205` 409 | 안내 `이미 본 영화는 보고 싶은 목록에 담을 수 없어요.`, 재조회 후 봤어요 눌림 | `14-409-already-watched.jpg` |
| 14 | 27205 화면이 관람일 때 다른 요청으로 관람 취소 후 별점 4.0 저장 | `PUT .../rating` 본문 `{"rating":4}` 409 | 팝업 안 안내 `봤어요를 먼저 눌러야 별점을 남길 수 있어요.`, 선택한 4.0 유지, 닫은 뒤 봤어요 해제 표시 | `15-409-watch-required.jpg` |
| 15 | 496243 관람 취소 | `DELETE /api/me/watched/496243` 204, 본문 없음 | 봤어요 해제 | `16-unwatch-confirm.jpg` |
| 16 | 다시 봤어요 | `PUT /api/me/watched/496243` 200, `ticket_number:"000005"` | `티켓 No.000005`, 컬렉션 `NO. 000005`, `000004`, `000002`, 아카이브 `총 3장 소장` | `17-rewatch-new-ticket.jpg`, `18-collection-after-rewatch.jpg` |
| 17 | 목록 전체 503(route 대체) 후 다시 시도 | 첫 응답 503, 재시도 200 | 장애 안내와 다시 시도 버튼, 재시도 후 목록 표시 | `19-watchlist-503-retry.jpg` |
| 18 | 부분 실패(route로 `truncated=true`, `total=null`, 첫 항목 `providers_status:"unavailable"`) | 200 | `일부만 보여요` 안내, 부제 `1편 이상`, 카드 `OTT 정보를 확인할 수 없어요.` | `20-watchlist-truncated.jpg` |
| 19 | 홈 인기 캐러셀 북마크 | `PUT /api/me/watchlist/1301248` 200, 이어서 홈 섹션 재조회 | 북마크 눌림 유지 | `21-home-bookmark.jpg` |

티켓 번호는 사용자별로 증가하며 지운 번호를 다시 쓰지 않는다. 13, 14번은 실제로 13번(000003 발급), 14번(000003 삭제), 13번 재실행(000004 발급, 캡처) 순서로 진행했다. 그래서 16번의 재관람 번호가 000005다.

## 4. UPD-006 A 체크리스트

| 번호 | 항목 | 상태 | 근거 |
|---|---|---|---|
| 1 | 봤어요, 북마크, 별점은 PUT 200 `MovieRecord` 사용, DELETE 204는 JSON 파싱 안 함 | 완료 | 3장 1, 3, 9, 12, 15번. `records.ts`의 DELETE는 `apiRequest<void>` |
| 2 | 봤어요 시 북마크 해제 반영, 409 안내 | 완료 | 3장 12, 13, 14번 |
| 3 | 상세와 포스터형이 같은 별점 팝업, 티켓형 도장과 값 공유, 숫자만 전송, 지우기는 DELETE | 완료 | 3장 3, 5, 6, 7, 8번. 요청 본문 `{"rating":4.5}`, `{"rating":3.5}` |
| 4 | 티켓 번호 문자열(앞자리 0 유지), KST 관람일 그대로, 재관람 시 새 티켓 | 완료 | 3장 1, 4, 16번 |
| 5 | 아카이브와 컬렉션이 같은 API와 `collection_total`, year와 q 필터는 숨김 | 완료 | 3장 4, 5, 16번. 화면에 연도, 검색 입력 없음, 요청에도 보내지 않음 |
| 6 | 보고 싶은 목록 OTT 상태, 부분 실패, 전체 502/503 로딩과 재시도 | 완료 | 3장 10, 11, 17, 18번. 17, 18번은 route로 응답을 바꿔 재현 |
| 7 | 변경 후 관련 화면 재조회, 서버 성공 뒤 도장 애니메이션, 실패 시 이전 값과 입력 유지 | 완료 | 3장 3, 7, 14, 19번. 실패한 저장은 팝업과 선택 값 유지 |

## 5. 그대로 둔 mock과 남은 일

- 알림(`NotificationBell`)은 API가 없어 `lib/api/mock/notifications`를 계속 쓴다.
- 주소의 `mock_state`, `mock_rating` 쿼리로 로딩, 오류 화면을 보던 기능은 실제 API 연결과 함께 없앴다.
- 보고 싶은 목록 화면은 Figma WF-15 프레임과 위치를 대조하지 않았다. 대조 후 치수 조정이 필요할 수 있다.
- 상세의 티켓 번호와 관람일은 상세 응답에 없어 관람 목록을 한 번 더 조회한다. 관람 기록이 매우 많아지면 단건 조회 API가 있는 편이 낫다.
