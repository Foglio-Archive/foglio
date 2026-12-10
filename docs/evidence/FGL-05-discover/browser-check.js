async (page) => {
  const base = "http://localhost:3027";
  const root = "docs/evidence/FGL-05-discover/";
  const results = [];
  const measurements = [];
  const check = (value, label) => {
    if (!value) throw new Error(label);
    results.push(label);
  };
  const ready = async () => {
    await page.locator("main h1:visible").waitFor();
    await page.waitForTimeout(850);
    await page.locator('[aria-label="영화 목록 불러오는 중"]').waitFor({ state: "detached" });
  };
  const visit = async (route) => { await page.goto(`${base}${route}`); await ready(); };
  const titles = () => page.locator("main ul[class*=grid]:visible li a p:first-of-type").allTextContents();
  const shot = async (name) => {
    // 개발 표시를 제외하고 서비스 화면만 캡처한다.
    await page.addStyleTag({ content: "nextjs-portal { display: none; }" });
    await page.locator("main img").evaluateAll((images) => Promise.all(images.map((image) => image.decode().catch(() => {}))));
    await page.screenshot({ path: `${root}${name}.png` });
  };
  const measure = async (screen, selectors) => {
    for (const [label, selector, expected] of selectors) {
      const actual = await page.locator(`${selector}:visible`).first().evaluate((el) => {
        const rect = el.getBoundingClientRect();
        return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
      });
      check(Object.entries(expected).every(([key, value]) => Math.abs(actual[key] - value) < 1), `${screen} ${label} 좌표와 크기`);
      measurements.push({ screen, label, expected, actual });
    }
  };
  const routes = [
    ["taste", "당신의 취향을 담은 영화"], ["now-playing", "현재 상영 중인 영화"],
    ["upcoming", "개봉을 기다리는 영화"], ["artists", "좋아하는 아티스트의 작품"],
    ["genres", "장르별 영화 탐색"], ["classics", "아직 만나지 못한 명작"], ["curation", "키노의 영화 큐레이션"],
  ];
  await page.setViewportSize({ width: 1920, height: 1080 });
  await visit("/discover/taste");
  // 데스크톱 반응형 규칙이 적용된 뒤에만 측정과 캡처를 시작한다.
  check(await page.locator('nav[aria-label="주요 메뉴"]').evaluate((el) => getComputedStyle(el).columnGap === "0px"), "1920 헤더 반응형 규칙 적용");
  for (const [route, title] of routes) {
    await visit(`/discover/${route}`);
    check(await page.getByRole("heading", { name: title, exact: true, level: 1 }).count() === 1, `${route} 제목`);
    check(await page.locator('nav[aria-label="주요 메뉴"] a[aria-current="page"]').textContent() === "홈", `${route} 홈 메뉴 활성`);
    check(await page.evaluate(() => document.documentElement.scrollWidth === 1920), `${route} 1920 가로 넘침 없음`);
    if (!["genres", "curation"].includes(route)) {
      check(await page.getByRole("group", { name: "탐색 필터" }).getByRole("button").count() === 4, `${route} 필터 칩 4개`);
      check(await page.getByRole("button", { name: /^OTT(?: \d+)?$/ }).count() === 0, `${route} OTT 드롭다운 없음`);
    }
  }
  // 홈의 더보기 두 곳이 해당 목록으로 연결되는지 실제 클릭으로 확인한다.
  for (const id of ["taste", "upcoming"]) {
    await visit("/");
    await page.locator(`#${id} a[href="/discover/${id}"]`).click();
    await page.waitForURL(`${base}/discover/${id}`);
    await ready();
    check(true, `홈 ${id} 더보기 이동`);
  }
  await visit("/discover/taste");
  await measure("taste", [
    ["제목", "main h1", { x: 258, y: 167, height: 57 }],
    ["설명", "main p[class*=subtitle]", { x: 258, y: 232, height: 26 }],
    ["구분선", "main div[class*=divider]", { x: 258, y: 283, width: 1403, height: 1 }],
    ["전체 칩", "main button[aria-pressed]", { x: 258, y: 308, width: 112, height: 44 }],
    ["내 OTT 칩", 'main button[aria-pressed]:nth-child(2)', { x: 386, y: 308, width: 142, height: 44 }],
    ["장르 칩", 'main div[class*=filters] > div:nth-child(3) button', { x: 544, y: 308, width: 142, height: 44 }],
    ["정렬 칩", 'main div[class*=filters] > div:nth-child(4) button', { x: 702, y: 308, width: 210, height: 44 }],
    ["첫 카드", "main ul[class*=grid]:visible li a", { x: 258, y: 421, width: 210, height: 358 }],
    ["포스터", "main ul[class*=grid] li a > div", { x: 258, y: 421, width: 210, height: 294 }],
    ...[543, 828, 1113, 1398].map((x, i) => [`${i + 2}열`, `main ul[class*=grid] li:nth-child(${i + 2}) a`, { x, y: 421, width: 210, height: 358 }]),
    ["둘째 행", "main ul[class*=grid] li:nth-child(6) a", { x: 258, y: 836, width: 210, height: 358 }],
  ]);
  check(await page.locator("main ul[class*=grid]:visible li a > div > img:last-child").first().evaluate((el) => getComputedStyle(el).objectFit === "cover"), "영화 포스터 cover 표시");
  check((await page.locator("main ul[class*=grid] p[class*=cardMeta]").allTextContents()).join("|") === ["선호 장르, SF", "높은 별점 작품과 유사", "선호 장르, 모험", "선호 장르, SF", "선호 장르, SF", "선호 장르, SF"].join("|"), "취향 추천 작품별 이유");
  await shot("impl-taste");

  await visit("/discover/genres");
  check(await page.locator('main ul:visible a[href^="/discover/genres/"]').count() === 19, "장르 19개");
  await measure("genres", [["첫 타일", "main ul li a", { x: 258, y: 321, width: 218, height: 166 }], ["둘째 행", "main ul li:nth-child(6) a", { x: 258, y: 519, width: 218, height: 166 }]]);
  check(await page.locator('main ul a[style*="linear-gradient"]').count() === 13, "장식 없는 장르 13개 그라디언트");
  check(await page.locator('main ul a img').count() === 6, "Figma 장르 장식 6개 유지");
  await shot("impl-genres");
  await page.getByRole("link", { name: "SF", exact: true }).click();
  await ready();
  check(page.url().endsWith("/discover/genres/878") && await page.getByRole("heading", { name: "SF 영화", exact: true }).count() === 1, "SF 타일에서 장르 상세 이동");
  await measure("genre-sf", [["첫 카드", "main ul[class*=grid]:visible li a", { x: 258, y: 421, width: 210, height: 358 }]]);
  await shot("impl-genre-sf");
  for (const [id, name] of [[878,"SF"],[10749,"로맨스"],[12,"모험"],[35,"코미디"],[53,"스릴러"],[18,"드라마"],[28,"액션"],[16,"애니메이션"],[80,"범죄"],[99,"다큐멘터리"],[10751,"가족"],[14,"판타지"],[36,"역사"],[27,"공포"],[10402,"음악"],[9648,"미스터리"],[10770,"TV 영화"],[10752,"전쟁"],[37,"서부"]]) {
    await visit(`/discover/genres/${id}`);
    check(await page.getByRole("heading", { name: `${name} 영화`, exact: true }).count() === 1, `${name} 장르 상세`);
  }
  await visit("/discover/curation");
  check(await page.locator('main ul:visible a[href^="/discover/curation/"]').count() === 3, "테마 3개");
  await measure("curation", [["첫 편집 카드", "main ul li a", { x: 258, y: 321, width: 448, height: 295 }], ["둘째 편집 카드", "main ul li:nth-child(2) a", { x: 735, y: 321, width: 448, height: 295 }], ["셋째 편집 카드", "main ul li:nth-child(3) a", { x: 1212, y: 321, width: 448, height: 295 }]]);
  await shot("impl-curation");
  await page.locator('main a[href="/discover/curation/lingering"]').click();
  await ready();
  check(await page.getByRole("heading", { name: "여운이 오래 남는 영화", exact: true }).count() === 1, "편집 카드에서 테마 상세 이동");
  check(await page.getByRole("link", { name: /키노의 영화 큐레이션/ }).getAttribute("href") === "/discover/curation", "테마 상세 뒤로 링크");
  await measure("theme-lingering", [["첫 카드", "main ul[class*=grid]:visible li a", { x: 258, y: 421, width: 210, height: 358 }]]);
  await shot("impl-theme-lingering");
  for (const [id, title] of [["space", "우주로 떠나는 영화"], ["visual", "영상미에 빠져드는 순간"]]) {
    await visit(`/discover/curation/${id}`);
    check(await page.getByRole("heading", { name: title, exact: true }).count() === 1, `${id} 테마 상세`);
  }
  await visit("/discover/now-playing?page=9");
  check(await page.getByRole("button", { name: "1페이지", exact: true }).getAttribute("aria-current") === "page", "범위를 벗어난 페이지 보정");
  const allTitles = await titles();
  check(await page.getByRole("button", { name: /^OTT(?: \d+)?$/ }).count() === 0, "전체 범위 OTT 드롭다운 없음");
  await page.getByRole("button", { name: "내 OTT", exact: true }).click();
  await page.waitForURL(/scope=my_ott/); await ready();
  check(!page.url().includes("page="), "내 OTT 전환 시 페이지 초기화");
  const subscribedTitles = await titles();
  check(!subscribedTitles.includes("컨택트") && subscribedTitles.includes("인셉션") && subscribedTitles.includes("마션"), "내 OTT는 구독 전체 포함, 왓챠 전용 제외");
  await page.getByRole("button", { name: "전체", exact: true }).click();
  await ready();
  check((await titles()).join() === allTitles.join() && (await titles()).includes("컨택트"), "전체 복귀 시 모든 작품 복원");
  await page.getByRole("button", { name: "장르", exact: true }).click();
  await page.getByRole("checkbox", { name: "공상과학" }).click();
  await page.waitForURL(/genre_ids=878/); await ready(); await page.getByRole("checkbox", { name: "로맨스" }).click();
  await page.waitForURL(/genre_ids=878%2C10749/); await page.keyboard.press("Escape"); await ready();
  check((await titles()).includes("패스트 라이브즈") && (await titles()).includes("인터스텔라"), "다중 장르 OR 필터");
  await page.getByRole("button", { name: "최신순", exact: true }).click();
  await page.getByRole("radio", { name: "평점순", exact: true }).click();
  await page.waitForURL(/sort=rating/); await page.keyboard.press("Escape"); await ready();
  check((await titles())[0] === "인터스텔라", "평점순 URL과 결과");
  const before = page.url();
  await page.evaluate(() => window.scrollTo(0, 220));
  await page.locator("main ul[class*=grid]:visible li a").first().click();
  await page.waitForURL(/\/movies\//); await page.goBack(); await ready();
  check(page.url() === before && await page.getByRole("button", { name: "장르 2", exact: true }).count() === 1, "상세 뒤로 가기 조건 복원");
  check(await page.evaluate(() => window.scrollY) >= 200, "상세 뒤로 가기 스크롤 복원");
  await visit("/discover/artists");
  await page.getByRole("button", { name: "아티스트", exact: true }).click();
  await page.getByRole("radio", { name: "셀린 송", exact: true }).click();
  await page.waitForURL(/artist=2518227/); await page.keyboard.press("Escape"); await ready();
  check((await titles()).join() === "패스트 라이브즈", "아티스트 선택과 결과");
  await measure("artists", [["아티스트 칩", 'main div[class*=filters] > div:nth-child(4) button', { x: 702, y: 308, width: 210, height: 44 }]]);
  for (const route of ["/discover/genres/unknown", "/discover/curation/unknown"]) {
    const response = await page.goto(`${base}${route}`);
    check(response.status() === 404 && await page.getByRole("heading", { name: "404", exact: true }).count() === 1, `${route} HTTP 404`);
  }
  await page.goto(`${base}/discover/taste?mock_state=loading`);
  await page.getByRole("status", { name: "영화 목록 불러오는 중" }).waitFor();
  check(await page.locator('[role="status"] [aria-hidden="true"]').count() === 10, "로딩 스켈레톤 10개");
  await shot("loading");
  await page.goto(`${base}/discover/taste?mock_state=error`);
  await page.getByRole("button", { name: "다시 시도", exact: true }).click();
  await page.getByRole("status", { name: "영화 목록 불러오는 중" }).waitFor();
  await page.getByRole("alert").filter({ hasText: "불러오지 못했어요" }).waitFor();
  check(true, "오류 재시도 시 로딩 후 응답 반영");
  await shot("error");
  await visit("/discover/taste?mock_state=empty");
  check(await page.getByText("추천 작품 0편", { exact: true }).count() === 1 && await page.getByText(/조건에 맞는 영화가 없어요/).count() === 1, "빈 결과 안내");
  await shot("empty");
  await visit("/discover/taste?scope=my_ott&mock_subs=none");
  check(await page.getByRole("link", { name: "구독 OTT 설정하기" }).count() === 1, "구독 없음 설정 연결");
  await visit("/discover/taste");
  check(await page.getByRole("button", { name: "이전 페이지" }).isDisabled() && await page.getByRole("button", { name: "다음 페이지" }).isDisabled(), "한 페이지 이전과 다음 경계");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of [...routes.map(([id]) => `/discover/${id}`), "/discover/genres/878", "/discover/curation/lingering"]) {
    await visit(route);
    check(await page.locator("main").evaluate((el) => el.scrollWidth <= 390), `${route} 390 본문 가로 넘침 없음`);
  }
  await visit("/discover/taste");
  await page.getByRole("button", { name: "장르", exact: true }).click();
  check(await page.locator("main").evaluate((el) => el.scrollWidth <= 390), "390 열린 장르 선택 가로 넘침 없음");
  await page.keyboard.press("Escape");
  await shot("mobile-390");
  return { assertions: results.length, results, measurements };
}
