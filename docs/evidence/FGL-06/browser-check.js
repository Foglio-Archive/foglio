async (page) => {
  // 개발 서버 주소와 캡처 폴더. 캡처 폴더는 저장소 루트에서 실행하는 기준의 상대 경로다.
  const base = "http://localhost:3026";
  const root = "docs/evidence/FGL-06/";
  const results = [];
  const check = (value, label) => {
    if (!value) throw new Error(label);
    results.push(label);
  };
  const titles = () => page.locator("ul[class*=grid] li a p:first-of-type").allTextContents();
  const countText = () => page.locator("p[class*=count]").textContent();
  // 주소가 바뀐 뒤 이전 목록이 남아 있을 수 있고 숨겨진 이전 화면도 DOM에 남으므로, 탐색 화면의 로딩 표시가 사라지고 mock 지연(300ms)이 지날 때까지 기다린다.
  const ready = async () => {
    await page.waitForTimeout(700);
    await page.waitForFunction(() => !document.querySelector("[aria-label='영화 목록 불러오는 중']"));
  };

  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(`${base}/search`);
  await ready();
  check((await countText()).includes("인기 영화 10편"), "기본 인기 목록 10편");
  check((await titles())[0] === "패스트 라이브즈", "기본 정렬은 인기순");
  check(await page.getByRole("button", { name: "OTT", exact: true }).isDisabled(), "전체 범위에서는 OTT 선택 비활성");

  // 한국어, 영문 제목 검색과 Enter, 검색 버튼
  await page.getByRole("searchbox").fill("인터스텔라");
  await page.getByRole("searchbox").press("Enter");
  await page.waitForURL(/q=/);
  await ready();
  check((await titles()).join() === "인터스텔라", "한국어 제목 검색");
  await page.getByRole("searchbox").fill("dune");
  await page.getByRole("button", { name: "검색", exact: true }).click();
  await page.waitForURL(/q=dune/);
  await ready();
  check((await titles()).join() === "듄: 파트 투", "영문 원제 검색");
  await page.screenshot({ path: `${root}search-dune.png` });

  // 없는 검색어
  await page.getByRole("searchbox").fill("없는영화제목");
  await page.getByRole("searchbox").press("Enter");
  await page.getByText(/맞는 영화가 없어요/).waitFor();
  check((await countText()).includes("0편"), "검색 결과 없음 안내");
  await page.screenshot({ path: `${root}no-results.png` });

  // 장르 필터(SF 878)와 정렬
  await page.goto(`${base}/search`);
  await ready();
  await page.getByRole("button", { name: "장르", exact: true }).click();
  await page.getByRole("checkbox", { name: "공상과학" }).click();
  await page.waitForURL(/genre_ids=878/);
  await page.keyboard.press("Escape");
  await ready();
  check((await countText()).includes("6편"), "SF 장르 6편");
  await page.screenshot({ path: `${root}genre-sf.png` });
  await page.getByRole("button", { name: "인기순", exact: true }).click();
  await page.getByRole("radio", { name: "평점순" }).click();
  await page.waitForURL(/sort=rating/);
  await page.keyboard.press("Escape");
  await ready();
  check((await titles())[0] === "인터스텔라", "평점순 첫 작품 인터스텔라 4.7");

  // 내 OTT 범위와 개별 OTT
  await page.goto(`${base}/search?scope=my_ott`);
  await ready();
  check(!(await page.getByRole("button", { name: "OTT", exact: true }).isDisabled()), "내 OTT 범위에서 OTT 선택 가능");
  const myOtt = await titles();
  check(!myOtt.includes("컨택트") && myOtt.includes("인셉션"), "내 OTT는 구독 OTT 작품만(왓챠 전용 컨택트 제외)");
  await page.getByRole("button", { name: "OTT", exact: true }).click();
  await page.getByRole("checkbox", { name: "디즈니+" }).click();
  await page.waitForURL(/provider_codes=disney_plus/);
  await page.keyboard.press("Escape");
  await ready();
  check((await titles()).sort().join() === ["그랜드 부다페스트 호텔", "마션", "패스트 라이브즈"].sort().join(), "디즈니+ 3편");
  await page.screenshot({ path: `${root}my-ott-disney.png` });
  await page.getByRole("button", { name: "전체", exact: true }).click();
  await page.waitForURL((url) => !url.search.includes("provider_codes"));
  check(true, "전체로 바꾸면 개별 OTT 해제");

  // 상세로 갔다가 뒤로 오면 조건 복원
  await page.goto(`${base}/search?q=%EB%A7%88%EC%85%98&sort=rating`);
  await ready();
  await page.locator("ul[class*=grid] li a").first().click();
  await page.waitForURL(/\/movies\/286217/);
  await page.goBack();
  await ready();
  check((await page.getByRole("searchbox").inputValue()) === "마션" && page.url().includes("sort=rating"), "뒤로 가기 시 검색어와 정렬 복원");

  // 구독 없음, 로딩, 오류와 재시도
  await page.goto(`${base}/search?scope=my_ott&mock_subs=none`);
  await page.getByText(/등록한 구독 OTT가 없어요/).waitFor();
  check(true, "구독 OTT 없음 안내");
  await page.screenshot({ path: `${root}no-subscription.png` });
  await page.goto(`${base}/search?mock_state=loading`);
  await page.getByRole("status", { name: /불러오는 중/ }).waitFor();
  check(true, "로딩 스켈레톤");
  await page.screenshot({ path: `${root}loading.png` });
  await page.goto(`${base}/search?mock_state=error`);
  await page.getByRole("button", { name: "다시 시도" }).click();
  await page.getByRole("alert").filter({ hasText: "불러오지 못했어요" }).waitFor();
  check(true, "오류와 다시 시도");
  await page.screenshot({ path: `${root}error.png` });

  // 페이지 번호: 결과가 한 페이지면 이전, 다음 비활성
  await page.goto(`${base}/search`);
  await ready();
  check(await page.getByRole("button", { name: "이전 페이지" }).isDisabled() && await page.getByRole("button", { name: "다음 페이지" }).isDisabled(), "한 페이지일 때 이전, 다음 비활성");
  check(await page.evaluate(() => document.documentElement.scrollWidth) === 1920, "1920 가로 넘침 없음");
  await page.screenshot({ path: `${root}desktop-1920.png` });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${base}/search`);
  await ready();
  check(await page.evaluate(() => document.querySelector("main").scrollWidth) <= 390, "390 본문 가로 넘침 없음");
  await page.screenshot({ path: `${root}mobile-390.png` });
  return { assertions: results.length, results };
}
