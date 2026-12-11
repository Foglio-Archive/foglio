// 상세 이동만 막아 링크의 실제 클릭 처리와 패널 닫힘을 같은 화면에서 검증한다.
async function clickNotificationLink(panel) {
  const link = panel.getByRole("link").first();
  await link.evaluate((element) => element.addEventListener("click", (event) => event.preventDefault(), { capture: true, once: true }));
  await link.click();
}

// 프로덕션 서버를 대상으로 Playwright로 실행하며 캡처 경로는 호출자가 지정한다.
export async function verifyNotifications(page, { baseURL = "http://127.0.0.1:3211", captureDir = "docs/evidence/FGL-11-A", width = 1920, height = 1080 } = {}) {
  const results = [];
  const crashes = [];
  let notificationRequests = 0;
  page.on("pageerror", (error) => crashes.push(error.message));
  page.on("request", (request) => {
    if (request.url().includes("/api/me/notifications")) notificationRequests += 1;
  });
  await page.setViewportSize({ width, height });
  const bell = page.getByRole("button", { name: /^알림(?:,|$)/ });
  const panel = page.getByRole("dialog", { name: "알림 목록" });
  // 실패 시 검증 이름을 남겨 실제 실패 지점을 재현한다.
  const check = (value, name) => {
    if (!value) throw new Error(name);
    results.push(name);
  };
  // 초기 조회와 열기 재조회를 모두 기다려 변경 버튼이 활성화된 상태를 확인한다.
  const open = async (scenario = "default") => {
    await page.goto(`${baseURL}/?notif_mock=1&notif_scenario=${scenario}`);
    await bell.click();
    await panel.waitFor();
    await panel.locator('[aria-busy="false"]').waitFor();
  };
  // 비교와 동작 증적은 실제 화면을 JPEG로 저장한다.
  const capture = async (name) => page.screenshot({ path: `${captureDir}/${name}-${width}.jpg`, type: "jpeg", quality: 88 });

  await open();
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 2개", "기본 미읽음 2개");
  check(await panel.getByRole("listitem").count() === 3, "목록 3개");
  check(await panel.locator("a .sr-only").filter({ hasText: "좋아하는 아티스트" }).count() === 2, "아티스트 사유");
  check(await panel.locator("a .sr-only").filter({ hasText: "보고 싶은 목록" }).count() === 2, "관심 목록 사유");
  check(await panel.getByRole("link").first().getAttribute("href") === "/movies/157336?notif_mock=1&notif_scenario=default", "영화 상세 링크");
  check(await panel.getByRole("button", { name: /읽음 처리$/ }).count() === 0, "개별 읽음 버튼 없음");
  check(await panel.locator("a .sr-only").evaluateAll((elements) => elements.every((element) => element.getBoundingClientRect().width <= 1)), "사유와 읽음 상태는 화면에서 숨김");
  check(await panel.getByRole("listitem").first().locator("a p").count() === 2, "메시지와 메타 두 줄 구조");
  check(await panel.getByRole("listitem").first().locator("a p").first().evaluate((element) => Number(getComputedStyle(element).fontWeight) >= 700), "메시지 굵게 표시");
  check(await panel.locator('li > div:last-child > span[aria-hidden="true"]').count() === 2, "초기 미읽음 점 2개");
  await capture("mixed");
  await panel.screenshot({ path: `${captureDir}/panel-${width}.jpg`, type: "jpeg", quality: 92 });
  await clickNotificationLink(panel);
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 1개", "단건 읽음 즉시 반영");
  check(await panel.count() === 0, "미읽음 링크 클릭 시 패널 닫기");
  await bell.click();
  await panel.locator('[aria-busy="false"]').waitFor();
  check(await panel.getByRole("listitem").first().locator('span[aria-hidden="true"]').count() === 0, "단건 읽음 점 제거");
  check(await panel.locator('li > div:last-child > span[aria-hidden="true"]').count() === 1, "나머지 미읽음 점 유지");
  await page.waitForFunction(() => !document.querySelector('[role="dialog"] button')?.disabled);
  await capture("read-one");
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).click();
  check(await bell.getAttribute("aria-label") === "알림", "전체 읽음 즉시 반영");
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).waitFor();
  await capture("read-all");
  await page.keyboard.press("Escape");
  check(await bell.evaluate((element) => element === document.activeElement), "Escape 종 초점 복귀");
  await bell.press("Enter");
  await panel.locator('[aria-busy="false"]').waitFor();
  check(await panel.evaluate((element) => element === document.activeElement), "열기 패널 초점");
  check(await bell.getAttribute("aria-label") === "알림", "열기 재조회 읽음 유지");
  await page.keyboard.press("Tab");
  check(await panel.evaluate((element) => element.contains(document.activeElement)), "Tab 패널 탐색");
  await page.locator("header").first().click({ position: { x: width - 5, y: 90 } });
  check(await panel.count() === 0, "외부 클릭 닫기");
  await bell.click();
  await panel.getByRole("link").first().click();
  await page.waitForURL("**/movies/157336?notif_mock=1&notif_scenario=default");
  check(await panel.count() === 0, "영화 상세 이동 및 닫기");

  await open("read-error");
  await clickNotificationLink(panel);
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 1개", "단건 실패 전 낙관적 반영");
  check(await panel.count() === 0, "실패 요청도 링크 클릭 시 패널 닫기");
  await bell.click();
  await panel.getByRole("alert").waitFor();
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 2개", "단건 실패 배지 복원");
  check(await panel.getByRole("listitem").first().locator('span[aria-hidden="true"]').count() === 1, "단건 실패 미읽음 점 복원");
  check((await panel.getByRole("alert").innerText()).includes("읽음 처리에 실패했어요"), "단건 실패 오류 안내");
  await capture("rollback-one");
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).click();
  check(await bell.getAttribute("aria-label") === "알림", "전체 실패 전 낙관적 반영");
  await panel.getByRole("alert").waitFor();
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 2개", "전체 실패 배지 복원");
  check(await panel.locator('li > div:last-child > span[aria-hidden="true"]').count() === 2, "전체 실패 목록 복원");
  await capture("rollback-all");

  await open("empty");
  check(await panel.getByText("새 알림이 없어요.").count() === 1, "성공 빈 목록");
  await capture("empty");
  await open("error");
  check(await panel.getByRole("alert").count() === 1, "조회 오류");
  await capture("error");
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await panel.getByRole("listitem").first().waitFor();
  check(await panel.getByRole("listitem").count() === 3, "오류 재시도 성공");
  await capture("retry");

  await open("overflow");
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 105개", "서버 전체 개수 105개");
  check(await bell.innerText() === "99+", "99+ 배지");
  check(await panel.getByRole("listitem").count() === 20, "첫 페이지 20개");
  const bounds = await panel.boundingBox();
  check(bounds.x >= 0 && bounds.x + bounds.width <= width && bounds.y + bounds.height <= height, "패널 화면 안쪽 배치");
  check(await panel.evaluate((element) => element.scrollWidth <= element.clientWidth), "긴 제목 가로 넘침 없음");
  await capture("overflow");
  await panel.getByRole("button", { name: "알림 더 보기" }).click();
  await page.waitForFunction(() => document.querySelectorAll('[aria-label="개봉 알림"] > li').length === 40);
  check(await panel.getByRole("listitem").count() === 40, "다음 페이지 누적");
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).click();
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).waitFor();
  check(await bell.getAttribute("aria-label") === "알림", "미로딩 페이지 포함 전체 읽음");
  check(notificationRequests === 0, "예시 모드 알림 API 요청 없음");

  const realResponse = page.waitForResponse((response) => response.url().includes("/api/me/notifications"));
  await page.goto(baseURL);
  const missing = await realResponse;
  await bell.click();
  await panel.getByRole("alert").waitFor();
  check(missing.status() >= 400, `실제 미구현 API HTTP ${missing.status()}`);
  check(await panel.getByRole("listitem").count() === 0, "실제 오류에 예시 목록 없음");
  await capture("real-missing");
  check(crashes.length === 0, "런타임 예외 없음");
  return { viewport: `${width}x${height}`, passed: results.length, results, crashes, realStatus: missing.status() };
}

// 실제 클라이언트의 HTTP 계약, 재시도, 조회와 변경 경합을 응답 제어로 검증한다.
export async function verifyNotificationsContract(page, { fixture, baseURL = "http://127.0.0.1:3211", captureDir = "docs/evidence/FGL-11-A" }) {
  const checks = [];
  const requests = [];
  let mode = "error";
  let releaseList;
  let releaseWrite;
  const listGate = new Promise((resolve) => { releaseList = resolve; });
  const writeGate = new Promise((resolve) => { releaseWrite = resolve; });
  const data = structuredClone(fixture);
  data.unread_count = 107;
  data.items[2].poster_url = null;
  // KST 자정 경계 양쪽과 지난 날짜를 고정해 상대 날짜 표시를 재현한다.
  data.items[0].created_at = "2026-12-09T15:00:00Z";
  data.items[1].created_at = "2026-12-09T14:59:59Z";
  data.items[2].created_at = "2026-12-07T15:00:00Z";
  await page.clock.install({ time: new Date("2026-12-10T04:00:00Z") });
  // 5xx를 빈 목록으로 오인하지 않고 실제 API 형식의 응답만 소비하게 한다.
  await page.route("**/api/me/notifications**", async (route) => {
    const request = route.request();
    requests.push({ method: request.method(), url: request.url(), body: request.postData(), headers: request.headers() });
    if (request.method() === "GET") {
      if (mode === "error") return route.fulfill({ status: 503, json: { error: { code: "UNAVAILABLE", message: "일시 장애" } } });
      if (mode === "loading") await listGate;
      return route.fulfill({ json: data });
    }
    if (mode === "write-error") {
      await writeGate;
      return route.fulfill({ status: 500, body: "temporary failure", contentType: "text/plain" });
    }
    if (request.method() === "PATCH") {
      const item = data.items.find((item) => request.url().endsWith(item.id));
      item.is_read = true;
      item.read_at ??= "2026-12-10T04:00:00Z";
      data.unread_count -= 1;
      return route.fulfill({ json: item });
    }
    data.items.forEach((item) => { item.is_read = true; item.read_at ??= "2026-12-10T04:00:00Z"; });
    data.unread_count = 0;
    return route.fulfill({ json: { unread_count: 0, updated_count: 106 } });
  });
  const bell = page.getByRole("button", { name: /^알림(?:,|$)/ });
  const panel = page.getByRole("dialog", { name: "알림 목록" });
  // 계약별 실패 원인을 분리해 요청 형식이 바뀌면 즉시 실패시킨다.
  const check = (value, name) => {
    if (!value) throw new Error(name);
    checks.push(name);
  };
  await page.goto(baseURL);
  await bell.click();
  await panel.getByRole("alert").waitFor();
  check(await panel.getByText("새 알림이 없어요.").count() === 0, "503은 빈 상태가 아닌 오류");
  await page.screenshot({ path: `${captureDir}/real-503-390.jpg`, type: "jpeg", quality: 88 });
  mode = "loading";
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await panel.getByText("알림을 불러오는 중...").waitFor();
  await page.screenshot({ path: `${captureDir}/loading-390.jpg`, type: "jpeg", quality: 88 });
  releaseList();
  await panel.getByRole("listitem").first().waitFor();
  check(await panel.getByText("포스터", { exact: true }).count() === 1, "포스터 누락 자리 표시자");
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 107개", "GET 전체 unread_count 사용");
  check(requests.every((request) => request.method !== "GET" || request.url.endsWith("?page=1&page_size=20")), "GET page와 page_size 계약");
  check(await panel.locator("time").nth(0).innerText() === "오늘", "KST 자정 이후 오늘 표시");
  check(await panel.locator("time").nth(1).innerText() === "어제", "KST 자정 이전 어제 표시");
  check(await panel.locator("time").nth(2).innerText() === "12. 08.", "KST 지난 날짜 표시");
  mode = "write-error";
  await clickNotificationLink(panel);
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 106개", "실제 PATCH 낙관적 갱신");
  check(await panel.count() === 0, "실제 PATCH 링크 클릭 시 패널 닫기");
  await bell.click();
  const before = requests.length;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  check(requests.length === before, "변경 중 포커스 재조회 차단");
  check(await panel.getByRole("button", { name: "모두 읽음", exact: true }).isDisabled(), "변경 중 전체 읽음 차단");
  releaseWrite();
  await panel.getByRole("alert").waitFor();
  check(await bell.getAttribute("aria-label") === "알림, 읽지 않은 알림 107개", "500 비JSON 응답 롤백");
  mode = "ready";
  await clickNotificationLink(panel);
  await bell.click();
  await page.waitForFunction(() => !document.querySelector('[role="dialog"] button')?.disabled);
  check(await panel.getByRole("listitem").first().locator('span[aria-hidden="true"]').count() === 0, "실제 PATCH 미읽음 점 제거");
  const patch = requests.find((request) => request.method === "PATCH");
  check(patch.url.endsWith(`/api/me/notifications/${data.items[0].id}`), "PATCH UUID 경로");
  check(patch.body === '{"read":true}', "PATCH JSON read=true");
  check(patch.headers["content-type"] === "application/json", "PATCH JSON Content-Type");
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).click();
  await panel.getByRole("button", { name: "모두 읽음", exact: true }).waitFor();
  const post = requests.find((request) => request.method === "POST");
  check(post.url.endsWith("/api/me/notifications/read-all") && post.body === null, "POST read-all 본문 없음");
  check(await bell.getAttribute("aria-label") === "알림", "POST 서버 unread_count 반영");
  const priorFocus = requests.filter((request) => request.method === "GET").length;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await panel.locator('[aria-busy="false"]').waitFor();
  check(requests.filter((request) => request.method === "GET").length === priorFocus + 1, "포커스 복귀 재조회");
  const priorPoll = requests.filter((request) => request.method === "GET").length;
  await page.clock.runFor(60_100);
  await panel.locator('[aria-busy="false"]').waitFor();
  check(requests.filter((request) => request.method === "GET").length >= priorPoll + 1, "60초 polling");
  await page.clock.resume();
  await page.unroute("**/api/me/notifications**");
  return { passed: checks.length, checks, methods: requests.map((request) => request.method) };
}

// 세션 만료(401)와 로그아웃 뒤 자동 재조회 중단, 배지 초기화를 실제 HTTP 클라이언트로 확인한다.
export async function verifyNotificationsAuth(page, { fixture, baseURL = "http://127.0.0.1:3211" } = {}) {
  const checks = [];
  let status = 200;
  let gets = 0;
  const data = structuredClone(fixture);
  data.unread_count = 3;
  // 화면 진입 확인(proxy)은 세션 쿠키만 보므로 시험용 값을 넣고, 서버는 Web에 닿지 않는 주소로 띄운다.
  await page.context().addCookies([{ name: "foglio_session", value: "test", url: baseURL }]);
  await page.clock.install({ time: new Date("2026-12-11T01:00:00Z") });
  await page.route("**/api/me/notifications**", async (route) => {
    if (route.request().method() !== "GET") return route.fulfill({ status: 405, json: {} });
    gets += 1;
    if (status === 401) return route.fulfill({ status: 401, json: { error: { code: "AUTH_REQUIRED", message: "로그인이 필요합니다." } } });
    return route.fulfill({ json: data });
  });
  const bell = page.getByRole("button", { name: /^알림(?:,|$)/ });
  // 실패 시 검증 이름을 남겨 실제 실패 지점을 재현한다.
  const check = (value, name) => {
    if (!value) throw new Error(name);
    checks.push(name);
  };
  await page.goto(baseURL);
  await page.waitForFunction(() => document.querySelector('button[aria-label^="알림"]')?.getAttribute("aria-label") === "알림, 읽지 않은 알림 3개");
  check(true, "로그인 상태 배지 3개");
  status = 401;
  await page.clock.runFor(60_100);
  await page.waitForFunction(() => document.querySelector('button[aria-label^="알림"]')?.getAttribute("aria-label") === "알림");
  check(await bell.getAttribute("aria-label") === "알림", "401 뒤 배지 초기화");
  const afterExpire = gets;
  await page.clock.runFor(180_000);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  check(gets === afterExpire, "401 뒤 polling과 포커스 재조회 중단");
  status = 200;
  await page.goto(baseURL);
  await page.waitForFunction(() => document.querySelector('button[aria-label^="알림"]')?.getAttribute("aria-label") === "알림, 읽지 않은 알림 3개");
  check(true, "다시 진입하면 조회 재개");
  await page.evaluate(() => window.dispatchEvent(new Event("foglio:session-cleared")));
  await page.waitForFunction(() => document.querySelector('button[aria-label^="알림"]')?.getAttribute("aria-label") === "알림");
  const afterLogout = gets;
  await page.clock.runFor(120_000);
  check(gets === afterLogout, "로그아웃 이벤트 뒤 배지 초기화와 polling 중단");
  await page.clock.resume();
  await page.unroute("**/api/me/notifications**");
  await page.context().clearCookies();
  return { passed: checks.length, checks };
}
