// 관람 3편과 즐겨찾기 2명을 등록한 전용 계정의 Playwright page로 실행한다.
// 실제 API 경로와 장애 응답 주입을 나눠 검증하고 인증정보는 저장하지 않는다.

// 별도 계정 없이 로컬 화면과 응답 fixture만으로 revision 충돌 복구를 검증한다.
export async function verifyTasteRevision(page, base = "http://localhost:3000") {
  const notice = "관람 기록이 바뀌어 리포트를 다시 불러왔어요. 다시 분석해 주세요.";
  const report = {
    year: null, available_years: [2026], revision: "fixture:original", watched_count: 1,
    runtime_minutes: 100, runtime_known_count: 1, genre_count: 1, genre_occurrences: 1,
    genres: [{ id: 18, name: "드라마", count: 1, percentage: 100 }],
    monthly: [{ month: "2026-12", count: 1 }], top_artists: [],
  };
  const checks = [];
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
    checks.push(name);
  };
  await page.route("**/api/me", (route) => route.fulfill({ json: { nickname: "검증", onboarding_completed: true } }));
  try {
    for (const failure of ["report_revision", "REPORT_CHANGED"]) {
      for (const changed of [false, true]) {
        const label = `${failure}, ${changed ? "새" : "같은"} revision`;
        let reports = 0;
        let analyses = 0;
        let releaseReport;
        let releaseAnalysis;
        const reportGate = new Promise((resolve) => { releaseReport = resolve; });
        const analysisGate = new Promise((resolve) => { releaseAnalysis = resolve; });
        const revision = changed ? "fixture:reloaded" : report.revision;
        const summary = "재시도한 분석 결과";
        await page.route("**/api/me/report*", async (route) => {
          reports += 1;
          if (reports > 1) await reportGate;
          await route.fulfill({ json: { ...report, revision: reports > 1 ? revision : report.revision } });
        });
        await page.route("**/api/ai/taste", async (route) => {
          analyses += 1;
          if (analyses === 1) {
            await route.fulfill(failure === "REPORT_CHANGED"
              ? { status: 409, json: { error: { code: "REPORT_CHANGED" } } }
              : { json: { report_revision: "fixture:stale", summary: "표시하면 안 되는 결과", recommendations: [] } });
          } else {
            check(route.request().postDataJSON().report_revision === revision, `${label}: 재시도 요청 revision`);
            await analysisGate;
            await route.fulfill({ json: { report_revision: revision, summary, recommendations: [] } });
          }
        });
        try {
          await page.goto(`${base}/mypage/report?taste_mock=1`);
          const panel = page.locator("aside[aria-labelledby='analysis-title']");
          const original = await panel.elementHandle();
          const reload = page.waitForRequest("**/api/me/report*");
          await page.getByRole("button", { name: "AI 분석 시작", exact: true }).click();
          await reload;
          await page.getByText(notice, { exact: true }).waitFor();
          check(await panel.getAttribute("aria-busy") === "false", `${label}: 재조회 중 분석 로딩 해제`);
          releaseReport();
          await page.locator("section[aria-labelledby='report-title'][aria-busy='false']").waitFor();
          check(await panel.getByRole("alert").innerText() === notice, `${label}: 재조회 후 안내 유지`);
          check(await original.evaluate((element) => element.isConnected) === !changed, `${label}: revision별 패널 수명`);
          check(await page.getByText("표시하면 안 되는 결과", { exact: true }).count() === 0, `${label}: 불일치 결과 폐기`);
          await panel.getByRole("button", { name: "AI 분석 시작", exact: true }).click();
          await panel.locator("[role='alert']").waitFor({ state: "detached" });
          check(await panel.getAttribute("aria-busy") === "true", `${label}: 새 분석 시작 시 안내 제거`);
          releaseAnalysis();
          await panel.getByText(summary, { exact: true }).waitFor();
          check(await panel.getAttribute("aria-busy") === "false", `${label}: 재시도 완료`);
        } finally {
          releaseReport();
          releaseAnalysis();
          await page.unroute("**/api/me/report*");
          await page.unroute("**/api/ai/taste");
        }
      }
    }
    return { passed: checks.length, checks };
  } finally {
    await page.unroute("**/api/me");
  }
}

export default async function verifyFgl08(sourcePage) {
  const base = "http://localhost:3000";
  // 전용 프로세스로 브라우저 배율과 다른 탭의 작업이 측정에 섞이지 않게 한다.
  const browser = await sourcePage.context().browser().browserType().launch({ channel: "chrome", headless: true });
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await context.addCookies(await sourcePage.context().cookies(base));
  const page = await context.newPage();
  const output = "docs/evidence/FGL-08-A";
  const checks = [];
  const measurements = {};
  const origin = { Origin: base };
  const roleNames = { all: "전체", director: "감독", actor: "배우", other: "기타" };
  const errors = [];
  const requests = [];
  const onError = (error) => errors.push(error.message);
  const onRequest = (request) => requests.push(new URL(request.url()).pathname);
  page.on("pageerror", onError);
  page.on("request", onRequest);

  // 검증 실패 지점과 조건을 결과에 남긴다.
  function check(condition, name) {
    if (!condition) throw new Error(name);
    checks.push(name);
  }

  // 쿠키가 붙는 실제 응답만 기준 데이터로 사용한다.
  async function get(path) {
    const response = await page.request.get(base + path);
    if (!response.ok()) throw new Error(`GET ${path}: ${response.status()}`);
    return response.json();
  }

  // 폰트와 이미지가 준비된 뒤 실제 화면을 저장한다.
  async function capture(name) {
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(Array.from(document.images, (image) => image.decode().catch(() => undefined)));
    });
    await page.screenshot({ path: `${output}/${name}.jpg`, type: "jpeg", quality: 85, scale: "css" });
  }

  // 프레임과 비교할 박스의 좌표를 CSS 픽셀로 측정한다.
  async function measure(selectors) {
    return page.evaluate((entries) => Object.fromEntries(Object.entries(entries).map(([name, selector]) => {
      const rect = document.querySelector(selector).getBoundingClientRect();
      return [name, { x: rect.x, y: rect.y, width: rect.width, height: rect.height }];
    })), selectors);
  }

  // 목업 전환 뒤에도 로딩과 최종 결과를 각각 기다린다.
  async function reportReady() {
    await page.getByRole("heading", { name: "선호하는 아티스트 TOP 3" }).waitFor();
    await page.locator("section[aria-labelledby='report-title'][aria-busy='false']").waitFor();
  }

  try {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto(base);
    check(await page.evaluate(() => innerWidth === 1920 && innerHeight === 1080 && devicePixelRatio === 1), "1920x1080 CSS 픽셀과 배율 100% 확인");
    for (const id of [21684, 525]) {
      const response = await page.request.put(base + `/api/me/artists/${id}`, { headers: origin });
      if (response.status() !== 200) throw new Error("즐겨찾기 준비 실패");
    }
    const report = await get("/api/me/report");
    const artists = await get("/api/me/artists");
    const person = await get("/api/people/525");
    check(report.watched_count === 3 && report.runtime_minutes === 448, "실제 관람 3편, 러닝타임 448분");
    check(artists.counts.all === 2 && artists.items.find((item) => item.person.id === 525).watched_count === 2, "전체 인원수와 개인 관람작 수 분리");

    await page.goto(base + "/mypage/report");
    await reportReady();
    check(await page.locator("[aria-labelledby='monthly-title'] ol > li").count() === report.monthly.length, "전체 기간 실제 연월만 표시");
    check(await page.getByRole("list", { name: "장르별 관람 비율" }).locator("li").count() === 4, "7개 장르는 상위3과 기타로 집계");
    const otherCount = report.genres.slice(3).reduce((sum, genre) => sum + genre.count, 0);
    check(await page.getByRole("list", { name: "장르별 관람 비율" }).locator("li").last().getAttribute("title") === `기타 ${otherCount}회, ${(otherCount / report.genre_occurrences * 100).toFixed(2)}%`, "장르 비율은 발생 횟수 기반");
    const years = await page.getByLabel("리포트 기간").locator("option").evaluateAll((options) => options.slice(1).map((option) => Number(option.value)));
    check(JSON.stringify(years) === JSON.stringify(report.available_years), "available_years로 연도 선택 구성");
    measurements.report = await measure({ heading: "#report-title", period: "[aria-label='리포트 기간']", stat: "dl > div", genre: "[aria-labelledby='genres-title']", month: "[aria-labelledby='monthly-title']", top: "[aria-labelledby='top-artists-title'] ol > li > a" });
    await capture("01-report-all");
    const year = report.available_years.at(-1);
    await page.getByLabel("리포트 기간").selectOption(String(year));
    await reportReady();
    check(await page.locator("[aria-labelledby='monthly-title'] ol > li").count() === 12, "연도 보기 12개월과 0건인 달 표시");
    await capture("02-report-year");
    const topLink = page.locator("[aria-labelledby='top-artists-title'] ol > li > a").first();
    check(await topLink.getAttribute("href") === `/people/${report.top_artists[0].id}`, "TOP3 실제 인물 ID와 이미지 연결");

    await page.goto(base + "/mypage/artists");
    await page.getByRole("button", { name: `전체 ${artists.counts.all}`, exact: true }).waitFor();
    await page.locator("[class*='artistCard']").first().waitFor();
    measurements.artists = await measure({ heading: "#artists-title", tabs: "[aria-label='아티스트 역할']", sort: "[aria-label='아티스트 정렬']", card: "[class*='artistCard']", portrait: "[class*='cardPortrait']", name: "[class*='artistCard'] h2" });
    await capture("03-artists-all");
    for (const role of ["director", "actor"]) {
      await page.getByRole("button", { name: `${roleNames[role]} ${artists.counts[role]}`, exact: true }).click();
      await page.locator("ul[aria-busy='false']").waitFor();
      check(await page.locator("[class*='artistCard']").count() === artists.counts[role], `${roleNames[role]} 탭은 겸업자를 포함한 서버 counts 사용`);
      await capture(role === "director" ? "04-artists-directors" : "05-artists-actors");
    }
    await page.getByLabel("아티스트 정렬").selectOption("name");
    await page.locator("ul[aria-busy='false']").waitFor();
    const sorted = await get("/api/me/artists?role=actor&sort=name");
    check(JSON.stringify(await page.locator("[class*='artistCard'] h2").allTextContents()) === JSON.stringify(sorted.items.map((item) => item.person.name)), "아티스트 이름순 실제 정렬");

    await page.goto(base + "/people/525");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
    const badges = page.locator("div[aria-label='활동 역할']");
    check(JSON.stringify(await badges.locator("span").allTextContents()) === JSON.stringify(person.roles.map((role) => roleNames[role] ?? role)), "인물의 모든 역할 배지 표시");
    check(JSON.stringify(await page.getByLabel("필모그래피 역할", { exact: true }).locator("option").evaluateAll((options) => options.slice(1).map((option) => option.value))) === JSON.stringify(person.available_roles), "available_roles 전체로 필모그래피 필터 구성");
    await capture("06-person-roles-favorite");
    await page.getByLabel("필모그래피 역할", { exact: true }).selectOption("director");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
    await page.getByLabel("필모그래피 관람 여부", { exact: true }).selectOption("yes");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
    check(await page.locator("a[href='/movies/157336']").count() === 1, "필모그래피 역할과 관람 필터 실제 연결");
    await capture("07-person-watched-director");
    const beforeToggle = requests.length;
    const [deleted] = await Promise.all([page.waitForResponse((response) => response.url().endsWith("/api/me/artists/525") && response.request().method() === "DELETE"), page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).click()]);
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 등록`, exact: true }).waitFor();
    check(deleted.status() === 204 && await deleted.text() === "", "즐겨찾기 DELETE 204 빈 본문 처리");
    check(requests.slice(beforeToggle).includes("/api/people/525") && requests.slice(beforeToggle).includes("/api/people/525/movies"), "즐겨찾기 변경 후 인물 상세와 필모그래피 재조회");
    await page.goto(base + "/mypage/artists");
    await page.getByRole("button", { name: "전체 1", exact: true }).waitFor();
    check(await page.locator("[class*='artistCard']").count() === 1, "즐겨찾기 해제 후 목록 갱신");
    await page.goto(base + "/");
    const home = await get("/api/home/sections/artists");
    check(home.items.every((movie) => !(movie.related_artists ?? []).some((artist) => artist.id === 525)), "즐겨찾기 해제 후 홈 artists에서 제외");
    await page.goto(base + "/people/525");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 등록`, exact: true }).waitFor();
    const [added] = await Promise.all([page.waitForResponse((response) => response.url().endsWith("/api/me/artists/525") && response.request().method() === "PUT"), page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 등록`, exact: true }).click()]);
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
    check(added.status() === 200 && (await added.json()).person.id === 525, "즐겨찾기 PUT 200 후 상세 갱신");

    await page.goto(base + "/movies/496243");
    await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).click();
    await page.getByRole("radio", { name: "3.5점", exact: true }).click();
    const [rated] = await Promise.all([page.waitForResponse((response) => response.url().endsWith("/api/me/watched/496243/rating") && response.request().method() === "PUT"), page.getByRole("button", { name: "저장", exact: true }).click()]);
    check(rated.status() === 200, "기존 기록 화면에서 별점 변경 성공");
    await page.getByRole("button", { name: "3.5 / 5.0", exact: true }).waitFor();
    await page.goto(base + "/mypage/report");
    await reportReady();
    const changedReport = await get("/api/me/report");
    check(changedReport.revision !== report.revision, "별점 변경 후 리포트 revision 변경과 재조회");
    await page.request.put(base + "/api/me/watched/496243/rating", { headers: origin, data: { rating: 4.5 } });

    await page.goto(base + "/movies/155");
    await page.getByRole("button", { name: "봤어요", exact: true }).waitFor();
    const [watched] = await Promise.all([page.waitForResponse((response) => response.url().endsWith("/api/me/watched/155") && response.request().method() === "PUT"), page.getByRole("button", { name: "봤어요", exact: true }).click()]);
    check(watched.status() === 200, "영화 상세에서 관람 변경 실제 저장");
    await page.goto(base + "/mypage/report");
    await reportReady();
    check((await get("/api/me/report")).watched_count === 4 && await page.locator("dl").innerText().then((text) => text.includes("4편")), "관람 변경 후 리포트 재조회");
    await page.goto(base + "/mypage/artists");
    await page.getByRole("button", { name: "전체 2", exact: true }).waitFor();
    check(await page.locator("[class*='artistCard']").filter({ has: page.locator("a[href='/people/525']") }).innerText().then((text) => text.includes("3편")), "관람 변경 후 아티스트 관람작 수 갱신");
    await page.goto(base + "/people/525");
    await page.getByLabel("필모그래피 관람 여부", { exact: true }).selectOption("yes");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
    check(await page.locator("a[href='/movies/155']").count() === 1, "관람 변경 후 필모그래피의 본 작품 갱신");
    await page.goto(base + "/movies/155");
    await page.getByRole("button", { name: "봤어요", exact: true }).click();
    const [unwatched] = await Promise.all([page.waitForResponse((response) => response.url().endsWith("/api/me/watched/155") && response.request().method() === "DELETE"), page.getByRole("button", { name: "기록 지우기", exact: true }).click()]);
    check(unwatched.status() === 204 && (await get("/api/me/report")).watched_count === 3, "관람 해제 후 원래 3편으로 복구");

    await page.goto(base + "/mypage/watchlist");
    await page.getByRole("button", { name: "듄: 파트 2 보고 싶은 목록에서 빼기", exact: true }).waitFor();
    measurements.watchlist = await measure({ heading: "#watchlist-title", tabs: "[aria-label='OTT 범위']", poster: "a[href='/movies/693134'] > div" });
    check(await page.locator("[title='내 구독 OTT'] img[src*='netflix']").count() === 1, "보고 싶은 목록에 공통 구독 OTT 로고 사용");
    await capture("08-watchlist-all");
    await page.getByRole("button", { name: "내 OTT", exact: true }).click();
    await page.waitForResponse((response) => response.url().includes("/api/me/watchlist?") && response.url().includes("scope=my_ott"));
    check(true, "보고 싶은 목록 내 OTT 범위 실제 API 연결");
    await capture("09-watchlist-my-ott");

    // 재현이 어려운 외부 장애와 정상 빈 응답은 별도 응답 주입으로 확인한다.
    for (const status of [502, 503]) {
      await page.route("**/api/me/artists?**", (route) => route.fulfill({ status, json: { error: { code: "UPSTREAM_UNAVAILABLE" } } }));
      await page.goto(base + "/mypage/artists");
      await page.locator("main").getByRole("alert").waitFor();
      check(await page.locator("main").getByRole("alert").innerText().then((text) => text.includes("잠시 응답하지")), `아티스트 ${status}는 정상 빈 목록과 구분`);
      await capture(`10-artists-${status}`);
      await page.unroute("**/api/me/artists?**");
      await page.getByRole("button", { name: "다시 시도", exact: true }).click();
      await page.getByRole("button", { name: "전체 2", exact: true }).waitFor();
      check(await page.locator("[class*='artistCard']").count() === 2, `아티스트 ${status} 재시도 실제 API 복구`);
    }
    await page.route("**/api/me/artists?**", (route) => route.fulfill({ json: { ...artists, items: [], total: 0, total_pages: 0, counts: { all: 0, director: 0, actor: 0 } } }));
    await page.goto(base + "/mypage/artists");
    await page.getByText("아직 좋아하는 아티스트가 없어요.", { exact: true }).waitFor();
    check(await page.locator("main").getByRole("alert").count() === 0, "정상 빈 아티스트 목록은 오류 아님");
    await capture("11-artists-empty");
    await page.unroute("**/api/me/artists?**");
    await page.route("**/api/me/artists?**", (route) => route.fulfill({ json: { ...artists, items: [{ ...artists.items[0], person: { ...artists.items[0].person, original_name: null, profile_url: null, roles: [] } }] } }));
    await page.goto(base + "/mypage/artists");
    await page.getByRole("img", { name: /프로필 사진 없음/ }).waitFor();
    check(await page.getByText("참여 작품 없음", { exact: true }).count() === 1, "카드 nullable 이름과 프로필 및 빈 역할 처리");
    await capture("12-artists-null-profile");
    await page.unroute("**/api/me/artists?**");

    for (const status of [502, 503]) {
      await page.route("**/api/me/report*", (route) => route.fulfill({ status, json: { error: { code: "UPSTREAM_UNAVAILABLE" } } }));
      await page.goto(base + "/mypage/report");
      await page.locator("main").getByRole("alert").waitFor();
      check(await page.locator("main").getByRole("alert").innerText().then((text) => text.includes("잠시 응답하지")), `리포트 ${status}는 빈 통계와 구분`);
      await page.unroute("**/api/me/report*");
      await page.getByRole("button", { name: "다시 시도", exact: true }).click();
      await reportReady();
      check(true, `리포트 ${status} 재시도 실제 API 복구`);
    }
    const emptyReport = { ...report, available_years: [], revision: "empty/opaque", watched_count: 0, runtime_minutes: 0, runtime_known_count: 0, genre_count: 0, genre_occurrences: 0, genres: [], monthly: [], top_artists: [] };
    await page.route("**/api/me/report*", (route) => route.fulfill({ json: emptyReport }));
    await page.goto(base + "/mypage/report");
    await reportReady();
    check(await page.getByRole("button", { name: "AI 분석 시작", exact: true }).isDisabled(), "관람 0건 AI 분석 버튼 비활성");
    await capture("13-report-empty");
    await page.unroute("**/api/me/report*");
    await page.route("**/api/me/report*", (route) => {
      const selected = new URL(route.request().url()).searchParams.get("year");
      return route.fulfill({ json: { ...report, year: selected ? Number(selected) : null, available_years: [2024, 2026], revision: selected ? "opaque:second" : "opaque:first", runtime_known_count: 2, runtime_minutes: 200, monthly: selected ? Array.from({ length: 12 }, (_, index) => ({ month: `${selected}-${String(index + 1).padStart(2, "0")}`, count: index === 0 ? 3 : 0 })) : [{ month: "2024-01", count: 1 }, { month: "2026-12", count: 2 }] } });
    });
    await page.goto(base + "/mypage/report");
    await reportReady();
    check(await page.getByText("러닝타임 미상 1편 제외", { exact: true }).count() === 1, "러닝타임 누락은 관람 수와 알려진 수의 차이");
    // FGL-10 취향 분석 계약대로 응답을 흉내 내고, 기간을 바꾸면 이전 분석 결과가 사라지는지 본다.
    const analysisSummary = "지금까지 3편을 기록했고, 가장 많이 본 장르는 드라마예요.";
    await page.route("**/api/ai/taste", (route) => route.fulfill({ json: { report_revision: route.request().postDataJSON().report_revision, summary: analysisSummary, recommendations: [] } }));
    await page.getByRole("button", { name: "AI 분석 시작", exact: true }).click();
    await page.getByText(analysisSummary, { exact: true }).waitFor();
    await page.getByLabel("리포트 기간").selectOption("2024");
    await reportReady();
    check(await page.getByText(analysisSummary, { exact: true }).count() === 0, "불투명 revision 변경 시 기존 분석 결과 초기화");
    await page.unroute("**/api/ai/taste");
    await capture("14-report-runtime-revision");
    await page.unroute("**/api/me/report*");

    // 작품이 없는 인물은 역할을 추측하거나 필터 선택지를 만들어 내지 않는다.
    await page.route("**/api/people/525", (route) => route.fulfill({ json: { ...person, original_name: null, profile_url: null, roles: [], available_roles: [] } }));
    await page.route("**/api/people/525/movies?**", (route) => route.fulfill({ json: { items: [], page: 1, page_size: 20, total: 0, total_pages: 0, has_next: false, truncated: false } }));
    await page.goto(base + "/people/525");
    await page.getByText("참여 작품이 없어요.", { exact: true }).waitFor();
    check(await page.locator("div[aria-label='활동 역할']").innerText() === "참여 작품 없음", "빈 PersonDetail.roles는 참여 작품 없음 표시");
    check(await page.getByLabel("필모그래피 역할", { exact: true }).locator("option").count() === 1, "빈 available_roles에는 전체 필터만 표시");
    await capture("15-person-empty-roles");
    await page.unroute("**/api/people/525");
    await page.unroute("**/api/people/525/movies?**");

    await page.route("**/api/me/artists/525", (route) => route.fulfill({ status: 503, json: { error: { code: "UPSTREAM_UNAVAILABLE" } } }));
    await page.goto(base + "/people/525");
    await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).click();
    await page.getByText("영화 정보를 확인하는 서비스가 잠시 응답하지 않아요. 다시 시도해 주세요.", { exact: true }).waitFor();
    check(await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).getAttribute("aria-pressed") === "true", "즐겨찾기 변경 실패 시 기존 상태 유지");
    await page.unroute("**/api/me/artists/525");

    const fiveGenres = report.genres.slice(0, 5).map((genre) => ({ ...genre, percentage: 0 }));
    await page.route("**/api/me/report*", (route) => route.fulfill({ json: { ...report, genre_count: 5, genres: fiveGenres } }));
    await page.goto(base + "/mypage/report");
    await reportReady();
    check(await page.getByRole("list", { name: "장르별 관람 비율" }).locator("li").count() === 5, "5개 이하 장르는 기타로 합치지 않고 모두 표시");
    const totalCount = fiveGenres.reduce((sum, genre) => sum + genre.count, 0);
    check(await page.getByRole("list", { name: "장르별 관람 비율" }).locator("li strong").first().innerText() === `${Math.round(fiveGenres[0].count / totalCount * 100)}%`, "서버 percentage 대신 count로 비율 재계산");
    await page.unroute("**/api/me/report*");

    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    await page.route("**/api/me/report*", async (route) => { await gate; await route.fulfill({ json: report }); });
    await page.goto(base + "/mypage/report");
    await page.getByRole("status", { name: "취향 리포트 불러오는 중", exact: true }).waitFor();
    await capture("16-report-loading");
    release();
    await reportReady();
    check(true, "리포트 지연 응답 로딩과 완료 구분");
    await page.unroute("**/api/me/report*");

    let releaseArtists;
    const artistGate = new Promise((resolve) => { releaseArtists = resolve; });
    await page.route("**/api/me/artists?**", async (route) => { await artistGate; await route.fulfill({ json: artists }); });
    await page.goto(base + "/mypage/artists");
    await page.getByRole("status", { name: "아티스트 불러오는 중", exact: true }).waitFor();
    await capture("17-artists-loading");
    releaseArtists();
    await page.getByRole("button", { name: "전체 2", exact: true }).waitFor();
    check(true, "아티스트 지연 응답 로딩과 완료 구분");
    await page.unroute("**/api/me/artists?**");

    for (const route of ["/mypage/report", "/mypage/artists", "/mypage/watchlist", "/people/525"]) {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(base + route);
      if (route === "/mypage/report") await reportReady();
      else if (route === "/people/525") await page.getByRole("button", { name: `${person.name} 좋아하는 아티스트 해제`, exact: true }).waitFor();
      else await page.locator(route.endsWith("artists") ? "[class*='artistCard']" : "[class*='watchlistGrid']").first().waitFor();
      check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${route} 모바일 가로 넘침 없음`);
    }
    check(errors.length === 0, "화면 자바스크립트 오류 없음");
    check(!requests.some((path) => path.startsWith("/api/ai/")), "범위 밖 AI 분석 API 호출 없음");
    return { passed: checks.length, checks, measurements };
  } finally {
    await page.unroute("**/api/me/artists?**");
    await page.unroute("**/api/me/report*");
    await page.unroute("**/api/people/525");
    await page.unroute("**/api/people/525/movies?**");
    await page.unroute("**/api/me/artists/525");
    page.off("pageerror", onError);
    page.off("request", onRequest);
    await browser.close();
  }
}

// 실계정이 필요한 전체 검증과 별도로 fixture 회귀만 실행할 수 있게 한다.
if (process.argv.includes("--taste-revision")) {
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const result = await verifyTasteRevision(page, process.env.TASTE_TEST_BASE_URL || "http://localhost:3000");
    if (errors.length) throw new Error(errors.join("\n"));
    console.log(JSON.stringify(result, null, 2));
  } finally {
    await browser.close();
  }
}
