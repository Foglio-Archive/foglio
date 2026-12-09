async (page) => {
  const base = "http://localhost:3023";
  // 저장소 루트에서 실행하는 기준의 상대 경로다.
  const root = "docs/evidence/FGL-07/";
  const key = "foglio.mock.archive.v1";
  const results = [];
  const check = (value, label) => {
    if (!value) throw new Error(label);
    results.push(label);
  };
  // 전용 검증 브라우저의 저장소만 비워 관람 등록 전 상태를 만든다.
  await page.goto(`${base}/movies/157336`);
  await page.evaluate((key) => localStorage.setItem(key, JSON.stringify({ lastTicket: 0, watched: {}, bookmarked: [] })), key);
  for (const [name, width, height] of [["desktop", 1920, 1080], ["mobile", 390, 844]]) {
    await page.setViewportSize({ width, height });
    const shot = async (label) => page.screenshot({ path: `${root}${name}-${label}.png` });
    const record = async () => page.evaluate((key) => JSON.parse(localStorage.getItem(key)), key);
    const detail = async () => {
      await page.goto(`${base}/movies/157336`);
      await page.getByRole("button", { name: "봤어요", exact: true }).waitFor();
    };
    const watch = () => page.getByRole("button", { name: "봤어요", exact: true });
    await detail();
    check(await page.getByRole("button", { name: "나의 별점", exact: true }).isDisabled(), `${name}: 미관람 별점 비활성`);
    await page.getByRole("button", { name: "보고 싶은 목록에 담기", exact: true }).click();
    await page.getByRole("button", { name: "보고 싶은 목록에서 빼기", exact: true }).waitFor();
    await watch().click();
    await page.getByRole("button", { name: "이미 본 영화는 보고 싶은 목록에 담을 수 없어요", exact: true }).waitFor();
    check((await record()).bookmarked.length === 0, `${name}: 관람 등록 시 관심 제거`);
    const first = (await record()).watched[157336];
    check(first.personal_rating === null, `${name}: 등록 초기 별점 null`);
    check(first.watched_date === new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10), `${name}: KST 날짜 자동 등록`);
    await page.getByRole("button", { name: "나의 별점", exact: true }).click();
    await page.getByRole("radio", { name: "3.5점", exact: true }).click();
    await shot("star-modal");
    await page.getByRole("button", { name: "저장", exact: true }).click();
    await page.getByRole("button", { name: "3.5 / 5.0", exact: true }).waitFor();
    await shot("detail-3.5");
    await page.goto(`${base}/mypage/archive`);
    await page.getByRole("img", { name: "내 별점 3.5점 도장", exact: true }).waitFor();
    check(await page.getByRole("button", { name: "이전 티켓" }).isDisabled() && await page.getByRole("button", { name: "다음 티켓" }).isDisabled(), `${name}: 1편 탐색 경계 비활성`);
    check(await page.evaluate(() => document.documentElement.scrollWidth) === width, `${name}: 아카이브 가로 넘침 없음`);
    await shot("archive-3.5");
    await page.goto(`${base}/mypage/archive/collection`);
    await page.getByRole("img", { name: "내 별점 3.5점 도장", exact: true }).waitFor();
    check(await page.evaluate(() => document.documentElement.scrollWidth) === width, `${name}: 티켓 보기 가로 넘침 없음`);
    await shot("ticket-3.5");
    await page.getByRole("button", { name: "포스터형", exact: true }).click();
    await page.getByRole("button", { name: "인터스텔라 내 별점 3.5점, 수정", exact: true }).waitFor();
    await shot("poster-3.5");
    await page.getByRole("button", { name: "인터스텔라 내 별점 3.5점, 수정", exact: true }).click();
    check(await page.getByRole("radio", { name: "3.5점", exact: true }).getAttribute("aria-checked") === "true", `${name}: 포스터 모달 기존 별점`);
    await page.getByRole("radio", { name: "2.5점", exact: true }).click();
    await page.getByRole("button", { name: "저장", exact: true }).click();
    await page.getByRole("button", { name: "인터스텔라 내 별점 2.5점, 수정", exact: true }).waitFor();
    await detail();
    await page.getByRole("button", { name: "2.5 / 5.0", exact: true }).waitFor();
    check(true, `${name}: 포스터 수정 후 상세 2.5 동기화`);
    await page.goto(`${base}/mypage/archive/collection`);
    await page.getByRole("button", { name: "도장 집기", exact: true }).click();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "도장 집기", exact: true }).waitFor();
    await page.getByRole("button", { name: "도장 집기", exact: true }).click();
    await page.getByRole("button", { name: "인터스텔라 티켓에 도장 찍기", exact: true }).click();
    const input = page.getByRole("spinbutton", { name: "별점 숫자" });
    check(await input.inputValue() === "2.5", `${name}: 도장 모달 기존 별점`);
    for (const invalid of ["0", "3.7", "5.5"]) {
      await input.fill(invalid);
      check(await page.getByRole("button", { name: "도장 찍기", exact: true }).isDisabled(), `${name}: 잘못된 별점 ${invalid} 거절`);
    }
    await input.fill("4.5");
    await shot("stamp-modal");
    await page.getByRole("button", { name: "도장 찍기", exact: true }).click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    await page.getByRole("img", { name: "내 별점 4.5점 도장", exact: true }).waitFor();
    await detail();
    await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).waitFor();
    await shot("detail-4.5");
    check(true, `${name}: 도장 수정 후 상세 4.5 동기화와 새로고침 유지`);
    // 저장 실패 시 입력 초안과 기존 저장 값이 모두 남는지 두 모달에서 확인한다.
    for (const kind of ["star", "stamp"]) {
      await page.goto(`${base}${kind === "star" ? "/movies/157336" : "/mypage/archive/collection"}?mock_rating=error`);
      if (kind === "star") {
        await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).click();
        await page.getByRole("radio", { name: "5.0점", exact: true }).click();
      } else {
        await page.getByRole("button", { name: "도장 집기", exact: true }).click();
        await page.getByRole("button", { name: "인터스텔라 티켓에 도장 찍기", exact: true }).click();
        await page.getByRole("spinbutton", { name: "별점 숫자" }).fill("5");
      }
      await page.getByRole("button", { name: kind === "star" ? "저장" : "도장 찍기", exact: true }).click();
      await page.getByRole("alert").filter({ hasText: "별점을 저장하지 못했어요." }).waitFor();
      check((await record()).watched[157336].personal_rating === 4.5, `${name}: ${kind} 실패 시 기존 4.5 유지`);
      check(kind === "star" ? await page.getByRole("radio", { name: "5.0점", exact: true }).getAttribute("aria-checked") === "true" : await page.getByRole("spinbutton", { name: "별점 숫자" }).inputValue() === "5", `${name}: ${kind} 실패 시 초안 유지`);
      await shot(`${kind}-save-error`);
    }
    await detail();
    await page.getByRole("button", { name: "4.5 / 5.0", exact: true }).click();
    await page.getByRole("button", { name: "별점 지우기", exact: true }).click();
    await page.getByRole("button", { name: "저장", exact: true }).click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    check((await record()).watched[157336].personal_rating === null, `${name}: 별점 지우기`);
    await page.goto(`${base}/mypage/archive/collection?view=poster`);
    await page.getByRole("button", { name: "인터스텔라 별점 등록", exact: true }).waitFor();
    await detail();
    await watch().click();
    await page.getByRole("button", { name: "기록 지우기", exact: true }).click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    check(!(await record()).watched[157336], `${name}: 관람 해제 시 기록과 별점 삭제`);
    await shot("removed");
    await watch().click();
    await page.getByRole("button", { name: "이미 본 영화는 보고 싶은 목록에 담을 수 없어요", exact: true }).waitFor();
    const next = (await record()).watched[157336];
    check(next.ticket_number !== first.ticket_number && next.ticket_id !== first.ticket_id && next.personal_rating === null, `${name}: 재등록 시 새 티켓과 미평가`);
    await watch().click();
    await page.getByRole("button", { name: "기록 지우기", exact: true }).click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    for (const [route, suffix] of [["/mypage/archive", "archive"], ["/mypage/archive/collection", "ticket"], ["/mypage/archive/collection?view=poster", "poster"]]) {
      for (const state of ["empty", "loading", "error"]) {
        await page.goto(`${base}${route}${route.includes("?") ? "&" : "?"}mock_state=${state}`);
        if (state === "empty") await page.getByRole("link", { name: "영화 탐색하기", exact: true }).waitFor();
        if (state === "loading") await page.getByRole("status", { name: /불러오는 중/ }).waitFor();
        if (state === "error") {
          await page.getByRole("button", { name: "다시 시도", exact: true }).click();
          await page.getByRole("alert").waitFor();
        }
        check(true, `${name}: ${suffix} ${state}${state === "error" ? " 재시도" : ""}`);
        await shot(`${suffix}-${state}`);
      }
    }
  }
  return { assertions: results.length, results };
}
