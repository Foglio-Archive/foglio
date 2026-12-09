async (page) => {
  // 저장소 루트에서 실행하는 기준의 상대 경로다.
  const root = "docs/evidence/FGL-07-figma/";
  const base = "http://localhost:3023";
  const key = "foglio.mock.archive.v1";
  const measurements = [];
  // 화면 비교용 관람 네 편만 구성하고 영화 정보와 포스터 응답은 그대로 사용한다.
  const watched = Object.fromEntries([666277, 157336, 693134, 120467].map((id, index) => [id, {
    ticket_id: `figma-${id}`, ticket_number: String(32 - index).padStart(6, "0"),
    watched_date: ["2025-02-14", "2025-02-08", "2025-01-28", "2025-01-20"][index],
    personal_rating: index === 0 || index === 1 ? null : 4.5, seq: 4 - index,
  }]));
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(`${base}/mypage/archive`);
  await page.evaluate(({ key, watched }) => localStorage.setItem(key, JSON.stringify({ lastTicket: 32, watched, bookmarked: [] })), { key, watched });
  // 개발 표시만 캡처에서 숨기고 실제 서비스 요소는 그대로 남긴다.
  const ready = async () => {
    await page.addStyleTag({ content: "nextjs-portal { display: none; }" });
    await page.evaluate(() => document.fonts.ready);
  };
  const measure = async (screen, label, selector, figma, nodeId) => {
    const rect = await page.locator(selector).first().evaluate((node) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return { x, y, width, height };
    });
    measurements.push({ screen, label, nodeId, figma, implementation: rect, maxDelta: Math.max(...Object.keys(figma).map((key) => Math.abs(figma[key] - rect[key]))) });
  };
  await page.reload();
  await page.getByRole("link", { name: /총.*장 소장/ }).waitFor();
  await ready();
  const nav = await page.locator("header nav").evaluate((node) => ({ gap: getComputedStyle(node).gap, classes: node.className }));
  if (nav.gap !== "0px" || !nav.classes.includes("lg:gap-0")) throw new Error("데스크톱 반응형 클래스 미적용");
  await measure("archive", "프로필 사진", '[class*="__profilePhoto"]', { x: 85.96875, y: 153.984375, width: 122.34375, height: 122.34375 }, "I3:197;2:44");
  await measure("archive", "활성 메뉴", 'nav[aria-label="마이페이지 메뉴"] a[aria-current="page"]', { x: 69.09375, y: 449.296875, width: 271.0546875, height: 73.828125 }, "I3:197;2:47");
  await measure("archive", "제목", "h1", { x: 616.171875, y: 159.2578125, width: 382, height: 62 }, "3:207");
  await measure("archive", "부제", '[class*="__archiveHeader"] > div > p', { x: 616.171875, y: 236.25, width: 489, height: 30 }, "3:208");
  await measure("archive", "소장 수 버튼", '[class*="__collectionLink"]', { x: 1427.2265625, y: 222.5390625, width: 232, height: 55 }, "64:1482");
  await measure("archive", "회전 티켓", '[class*="__frontTicket"]', { x: 675.234375, y: 327.2, width: 866.568257, height: 541.70494 }, "3:216");
  await measure("archive", "이전 버튼", 'button[aria-label="이전 티켓"]', { x: 872.4609375, y: 947.109375, width: 58.0078125, height: 58.0078125 }, "3:320");
  await page.screenshot({ path: `${root}impl-archive.png` });
  await page.goto(`${base}/mypage/archive/collection`);
  await page.getByRole("button", { name: "도장 집기", exact: true }).waitFor();
  await ready();
  await measure("ticket", "제목", "h1", { x: 569.765625, y: 174.0234375, width: 221, height: 58 }, "3:353");
  await measure("ticket", "티켓형 버튼", '[role="group"] button', { x: 570.8203125, y: 290.0390625, width: 158.203125, height: 48.515625 }, "3:355");
  await measure("ticket", "정렬 상자", '[class*="__sort"]:has(select)', { x: 1392.421875, y: 290.0390625, width: 263.671875, height: 48.515625 }, "3:361");
  await measure("ticket", "첫 티켓", '[class*="__ticketGrid"] > li > a > div', { x: 569.765625, y: 369.140625, width: 513, height: 303.75 }, "3:364");
  await measure("ticket", "둘째 티켓", '[class*="__ticketGrid"] > li:nth-child(2) > a > div', { x: 1118.203125, y: 369.140625, width: 513, height: 303.75 }, "3:470");
  await measure("ticket", "첫 포스터 슬롯", '[class*="__ticketPoster"]', { x: 847.195625, y: 448.110625, width: 203.175, height: 192.375 }, "I3:364;2:71");
  await measure("ticket", "도장 도구", '[aria-label="도장 도구"]', { x: 1695, y: 392, width: 197, height: 270 }, "74:1476");
  await page.screenshot({ path: `${root}impl-ticket.png` });
  await page.getByRole("button", { name: "도장 집기", exact: true }).click();
  await page.screenshot({ path: `${root}impl-armed.png` });
  await page.getByRole("button", { name: "패스트 라이브즈 티켓에 도장 찍기", exact: true }).click();
  await page.getByRole("spinbutton", { name: "별점 숫자" }).fill("4.5");
  // 시작 이벤트에서 정지해 도구 호출 시간 때문에 짧은 애니메이션을 놓치지 않게 한다.
  await page.evaluate(() => {
    const pausePress = (event) => {
      if (event.animationName !== "stamp-press") return;
      event.target.getAnimations().forEach((animation) => { animation.pause(); animation.currentTime = 100; });
      document.removeEventListener("animationstart", pausePress);
    };
    document.addEventListener("animationstart", pausePress);
  });
  await page.getByRole("button", { name: "도장 찍기", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  const stamp = page.locator('[class*="__ticketGrid"] > li:first-child [role="img"][aria-label="내 별점 4.5점 도장"]');
  await stamp.waitFor();
  if (!await stamp.evaluate((node) => node.getAnimations().some((animation) => animation.playState === "paused"))) throw new Error("압착 구간 정지 실패");
  await page.screenshot({ path: `${root}impl-press.png` });
  await stamp.evaluate((node) => node.getAnimations().forEach((animation) => animation.finish()));
  await page.screenshot({ path: `${root}impl-stamped.png` });
  await page.getByRole("button", { name: "포스터형", exact: true }).click();
  await page.locator('[class*="__posterGrid"]').waitFor();
  await measure("poster", "첫 포스터", '[class*="__posterImage"]', { x: 569.765625, y: 374.4140625, width: 242.578125, height: 339.609375 }, "I3:825;2:161");
  await measure("poster", "별점 버튼", '[class*="__posterRating"]', { x: 569.765625, y: 801.5625, width: 242.578125, height: 48.515625 }, "3:841");
  await page.screenshot({ path: `${root}impl-poster.png` });
  await page.getByRole("button", { name: "패스트 라이브즈 내 별점 4.5점, 수정", exact: true }).click();
  await page.getByRole("radio", { name: "4.5점", exact: true }).waitFor();
  await page.screenshot({ path: `${root}impl-poster-modal.png` });
  await page.getByRole("button", { name: "취소", exact: true }).click();
  const mobile = [];
  for (const [name, route] of [["archive", "/mypage/archive"], ["ticket", "/mypage/archive/collection"], ["poster", "/mypage/archive/collection?view=poster"]]) {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}${route}`);
    await page.locator('main a[href^="/movies/"]').first().waitFor();
    await ready();
    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    if (scrollWidth !== 390) throw new Error(`${name}: 가로 넘침`);
    mobile.push({ name, viewport: 390, scrollWidth });
    await page.screenshot({ path: `${root}mobile-${name}.png`, fullPage: true });
  }
  return { viewport: [1920, 1080], fixtureCount: 4, nav, measurements, mobile };
}
