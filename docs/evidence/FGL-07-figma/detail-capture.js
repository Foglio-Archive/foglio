async (page) => {
  // 저장소 루트에서 실행하는 기준의 상대 경로다.
  const root = "docs/evidence/FGL-07-figma/";
  const base = "http://localhost:3023";
  const key = "foglio.mock.archive.v1";
  const measurements = [];
  const checks = [];
  const check = (value, label) => {
    if (!value) throw new Error(label);
    checks.push(label);
  };
  // 비교용 네 편만 구성하고 실제 영화 정보와 포스터 응답은 유지한다.
  const watched = Object.fromEntries([666277, 157336, 693134, 120467].map((id, index) => [id, {
    ticket_id: `figma-${id}`, ticket_number: String(32 - index).padStart(6, "0"),
    watched_date: ["2025-02-14", "2025-02-08", "2025-01-28", "2025-01-20"][index],
    personal_rating: index === 0 ? null : 4.5, seq: 4 - index,
  }]));
  // 글꼴과 포스터가 자리잡은 뒤 개발 표시만 숨겨 촬영한다.
  const shot = async (name, locator) => {
    await page.evaluate(() => document.fonts.ready);
    await page.addStyleTag({ content: "nextjs-portal { display: none; }" });
    await page.evaluate(async () => {
      await Promise.all(Array.from(document.images).filter((img) => {
        const r = img.getBoundingClientRect();
        return r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
      }).map((img) => img.complete ? Promise.resolve() : new Promise((resolve) => {
        img.addEventListener("load", resolve, { once: true });
        img.addEventListener("error", resolve, { once: true });
      })));
    });
    await page.screenshot({ path: `${root}detail-${name}.png` });
    if (locator) await locator.screenshot({ path: `${root}detail-${name}-crop.png` });
  };
  // 팝업 내부 좌표는 테두리를 포함한 원본 프레임을 기준으로 측정한다.
  const measure = async (label, locator, figma, nodeId, relative = false) => {
    const rect = await locator.evaluate((node, relative) => {
      const r = node.getBoundingClientRect();
      const frame = relative ? node.closest("dialog").getBoundingClientRect() : { x: 0, y: 0 };
      return { x: r.x - frame.x, y: r.y - frame.y, width: r.width, height: r.height };
    }, relative);
    measurements.push({ label, nodeId, figma, implemented: rect });
  };
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(`${base}/mypage/archive`);
  await page.evaluate(({ key, watched }) => localStorage.setItem(key, JSON.stringify({ lastTicket: 32, watched, bookmarked: [] })), { key, watched });
  await page.reload();
  await page.getByRole("link", { name: "패스트 라이브즈 상세 보기", exact: true }).waitFor();
  const header = await page.locator('header nav[aria-label="주요 메뉴"]').evaluate((n) => ({ gap: getComputedStyle(n).gap, marginLeft: getComputedStyle(n).marginLeft }));
  check(header.gap === "0px" && header.marginLeft === "74px", "1920px 헤더 반응형 클래스 적용");
  await shot("archive");
  await page.goto(`${base}/mypage/archive/collection`);
  await page.getByRole("button", { name: "도장 집기", exact: true }).waitFor();
  await measure("첫 티켓", page.locator('[class*="__ticketGrid"] > li > a > div').first(), { x: 569.765625, y: 369.140625, width: 513, height: 303.75 }, "3:364");
  await measure("도장 도구", page.getByRole("complementary", { name: "도장 도구" }), { x: 1695, y: 392, width: 197, height: 270 }, "74:1476");
  await shot("ticket");
  await page.getByRole("button", { name: "도장 집기", exact: true }).click();
  await shot("armed");
  await page.getByRole("button", { name: "패스트 라이브즈 티켓에 도장 찍기", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const input = page.getByRole("spinbutton", { name: "별점 숫자" });
  await input.fill("4.5");
  await page.getByRole("heading", { name: "도장에 별점 입력" }).click();
  await measure("도장 팝업", dialog, { x: 730, y: 285, width: 460, height: 510 }, "75:1628");
  await measure("도장 미리보기", dialog.getByRole("img", { name: "내 별점 4.5점 도장" }), { x: 159, y: 116, width: 142, height: 142 }, "75:1631", true);
  await measure("도장 입력 영역", dialog.locator('[class*="__inputRow"]'), { x: 32, y: 322, width: 396, height: 62 }, "75:1645", true);
  await measure("도장 저장 버튼", dialog.getByRole("button", { name: "도장 찍기", exact: true }), { x: 236, y: 438, width: 192, height: 48 }, "75:1651", true);
  check(await dialog.getByRole("img", { name: "내 별점 4.5점 도장" }).evaluate((n) => getComputedStyle(n).rotate === "0deg"), "숫자 입력 미리보기 회전 없음");
  await shot("stamp-filled", dialog);
  await page.getByRole("button", { name: "취소", exact: true }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "포스터형", exact: true }).click();
  await measure("포스터 별점 버튼", page.locator('[class*="__posterRating"]').first(), { x: 569.765625, y: 801.5625, width: 242.578125, height: 48.515625 }, "3:841");
  await shot("poster");
  await page.getByRole("button", { name: "패스트 라이브즈 별점 등록", exact: true }).click();
  await measure("별점 팝업", dialog, { x: 730, y: 280, width: 460, height: 520 }, "108:211");
  await measure("별점 포스터", dialog.locator('[class*="__poster"]').first(), { x: 185, y: 85, width: 90, height: 130 }, "108:214", true);
  await measure("별점 선택 영역", dialog.getByRole("radiogroup"), { x: 110, y: 353, width: 240, height: 58 }, "108:218-222", true);
  await measure("별점 취소 버튼", dialog.getByRole("button", { name: "취소", exact: true }), { x: 25, y: 458, width: 195, height: 45 }, "108:224", true);
  await measure("별점 저장 버튼", dialog.getByRole("button", { name: "저장", exact: true }), { x: 240, y: 458, width: 195, height: 45 }, "108:227", true);
  await shot("star-empty", dialog);
  await page.getByRole("radio", { name: "4.5점", exact: true }).click();
  await page.keyboard.press("ArrowLeft");
  check(await page.getByRole("radio", { name: "4.0점", exact: true }).getAttribute("aria-checked") === "true", "별점 방향키 0.5점 이동");
  await page.keyboard.press("ArrowRight");
  await page.getByRole("heading", { name: "내 별점", exact: true }).click();
  await shot("star-filled", dialog);
  await page.keyboard.press("Escape");
  check(await page.getByRole("button", { name: "패스트 라이브즈 별점 등록", exact: true }).evaluate((n) => document.activeElement === n), "ESC 닫기 후 원래 버튼 포커스 복귀");
  await page.goto(`${base}/movies/157336`);
  await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).waitFor();
  await measure("봤어요 버튼", page.getByRole("button", { name: "봤어요", exact: true }), { x: 1235.27, y: 719.3, width: 153.984, height: 46.406 }, "108:5859");
  await measure("상세 별점 버튼", page.getByRole("button", { name: "4.5 / 5.0", exact: true }), { x: 1401.91, y: 719.3, width: 184.57, height: 46.406 }, "108:5862");
  await shot("records-rated", page.locator('section[aria-labelledby="records-title"]'));
  const providerLogos = await page.locator('[class*="__providerList"] li').evaluateAll((nodes) => nodes.map((n) => ({ name: n.textContent, logo: !!n.querySelector("img"), loaded: !!n.querySelector("img")?.naturalWidth })));
  check(providerLogos.every((item) => item.logo && item.loaded), "표시 중인 OTT 칩 로고 로드");
  await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).click();
  await page.getByRole("button", { name: "별점 지우기", exact: true }).click();
  await shot("star-interstellar-empty", dialog);
  await page.getByRole("radio", { name: "4.5점", exact: true }).click();
  await page.getByRole("heading", { name: "내 별점", exact: true }).click();
  await shot("star-interstellar-filled", dialog);
  await page.keyboard.press("Escape");
  // 긴 작품명은 데이터 변경 없이 렌더링 결과만 바꿔 말줄임 처리를 점검한다.
  await page.goto(`${base}/mypage/archive/collection?view=poster`);
  await page.locator('[class*="__posterTitle"]').first().waitFor();
  check(await page.locator('[class*="__posterTitle"]').first().evaluate((n) => {
    n.textContent = "그랜드 부다페스트 호텔 긴 제목 확인 ".repeat(8);
    return getComputedStyle(n).textOverflow === "ellipsis" && n.scrollWidth > n.clientWidth;
  }), "긴 포스터 제목 말줄임");
  await shot("long-title");
  const mobile = [];
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [name, path] of [["archive", "/mypage/archive"], ["ticket", "/mypage/archive/collection"], ["poster", "/mypage/archive/collection?view=poster"]]) {
    await page.goto(`${base}${path}`);
    await page.locator('main a[href^="/movies/"]').first().waitFor();
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    check(width === 390, `390px ${name} 가로 넘침 없음`);
    mobile.push({ name, scrollWidth: width });
    await shot(`mobile-${name}`);
  }
  await page.goto(`${base}/movies/157336`);
  await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).waitFor();
  await page.locator('section[aria-labelledby="records-title"]').scrollIntoViewIfNeeded();
  const detailMobile = await page.locator('section[aria-labelledby="records-title"]').evaluate((n) => {
    const r = n.getBoundingClientRect();
    const p = document.querySelector('[class*="__page"]').getBoundingClientRect();
    return { records: { x: r.x, width: r.width }, page: { x: p.x, width: p.width }, scrollWidth: document.documentElement.scrollWidth };
  });
  check(detailMobile.records.x >= 0 && detailMobile.records.x + detailMobile.records.width <= 390, "390px 내 기록 영역 화면 안 배치");
  await shot("mobile-records", page.locator('section[aria-labelledby="records-title"]'));
  await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).click();
  await shot("mobile-star", dialog);
  check(await dialog.evaluate((n) => n.getBoundingClientRect().width === 358), "390px 별점 팝업 너비 358px");
  return { measurements, checks, header, providerLogos, mobile, detailMobile };
}
