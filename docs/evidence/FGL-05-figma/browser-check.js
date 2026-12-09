async (page) => {
  const results = [];
  // 기존 증적의 사용자 흐름을 같은 브라우저에서 다시 검증한다.
  const check = (name, condition, detail) => {
    results.push({ name, pass: Boolean(condition), detail });
    if (!condition) throw new Error(`${name}: ${JSON.stringify(detail)}`);
  };
  const active = () => page.locator('#popular [data-expanded="true"]');
  const activeId = () => active().locator('a').first().getAttribute('href');
  const ready = async () => {
    await page.getByRole('button', { name: '패스트 라이브즈 펼치기', exact: true }).waitFor();
    await page.locator('#my-ott [data-movie-id]').first().waitFor();
  };
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('http://localhost:3021');
  await ready();
  const nav = await page.locator('header nav a').evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().x));
  check('1920px 헤더 CSS 반영', nav.join(',') === '375,465,566', nav);
  check('첫 작품과 이전 화살표', await activeId() === '/movies/157336' && await page.getByRole('button', { name: '이전 작품', exact: true }).isDisabled());
  for (let repeat = 0; repeat < 5; repeat++) {
    await page.getByRole('button', { name: '다음 작품', exact: true }).click();
    check(`한 번 클릭 한 작품 이동 ${repeat + 1}`, await activeId() === '/movies/666277');
    await page.getByRole('button', { name: '이전 작품', exact: true }).click();
    check(`이전 작품 복귀 ${repeat + 1}`, await activeId() === '/movies/157336');
  }
  await page.getByRole('button', { name: '패스트 라이브즈 펼치기', exact: true }).click();
  await active().getByText('시청 가능한 OTT').waitFor();
  await page.getByRole('button', { name: 'OTT 1곳 더 보기', exact: true }).waitFor();
  await page.getByRole('button', { name: 'OTT 1곳 더 보기', exact: true }).click();
  check('확장 OTT 더 보기', await active().getByRole('img', { name: '왓챠', exact: true }).count() === 1);
  await page.getByRole('button', { name: '보고 싶은 목록에 담기', exact: true }).click();
  check('북마크 토글', await page.getByRole('button', { name: '보고 싶은 목록에서 빼기', exact: true }).getAttribute('aria-pressed') === 'true');
  await page.getByRole('button', { name: '마션 펼치기', exact: true }).click();
  check('마지막 작품과 다음 화살표', await activeId() === '/movies/286217' && await page.getByRole('button', { name: '다음 작품', exact: true }).isDisabled());
  await page.locator('#my-ott').getByRole('button', { name: 'Apple TV', exact: true }).click();
  await page.getByText('선택한 OTT에서 볼 수 있는 영화가 없어요.').waitFor();
  check('Apple TV 빈 상태', await page.locator('#my-ott [data-movie-id]').count() === 0);
  await page.locator('#my-ott').getByRole('button', { name: '디즈니+', exact: true }).click();
  await page.locator('#my-ott [data-movie-id="286217"]').waitFor();
  const disney = await page.locator('#my-ott [data-movie-id]').evaluateAll(nodes => nodes.map(node => Number(node.dataset.movieId)));
  check('디즈니 필터 회귀', disney.join(',') === '666277,120467,286217', disney);
  await page.getByRole('button', { name: '이번 주', exact: true }).click();
  await page.locator('#trending [data-movie-id="120467"]').first().waitFor();
  await page.waitForFunction(() => document.querySelector('#trending [data-movie-id]')?.dataset.movieId === '120467');
  check('주간 순위와 설명 전환', (await page.locator('#trending').innerText()).includes('이번 주의 영화'));
  check('TOP 10 열 작품', await page.locator('#trending [data-movie-id]').count() === 10);
  await page.getByRole('button', { name: '다음 순위 5개', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#trending ol').scrollLeft > 1400);
  check('다음 다섯 작품 이동', await page.getByRole('button', { name: '다음 순위 5개', exact: true }).isDisabled());
  await page.getByRole('button', { name: '이전 순위 5개', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#trending ol').scrollLeft < 1);
  check('이전 다섯 작품 복귀', await page.getByRole('button', { name: '이전 순위 5개', exact: true }).isDisabled());
  const dates = await page.locator('#upcoming').innerText();
  check('KST 개봉일과 D-DAY', /\d{4}\.\d{2}\.\d{2} \| D-3/.test(dates), dates.slice(-100));
  await page.getByRole('button', { name: 'OTT 구독 추가', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'prime video', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '취소', exact: true }).click();
  check('구독 변경 취소', await page.locator('#my-ott').getByRole('button', { name: 'Prime Video', exact: true }).count() === 0);
  await page.getByRole('button', { name: 'OTT 구독 추가', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'prime video', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '적용', exact: true }).click();
  check('Prime Video 구독 추가', await page.locator('#my-ott').getByRole('button', { name: 'Prime Video', exact: true }).count() === 1);
  await page.getByRole('button', { name: 'OTT 구독 추가', exact: true }).click();
  await page.keyboard.press('Escape');
  check('구독 모달 ESC와 포커스 복귀', await page.getByRole('dialog').count() === 0 && await page.getByRole('button', { name: 'OTT 구독 추가', exact: true }).evaluate(el => el === document.activeElement));
  for (const state of ['loading', 'empty', 'error']) {
    await page.goto(`http://localhost:3021/?mock_state=${state}`);
    if (state === 'loading') await page.locator('[aria-busy="true"]').first().waitFor();
    else if (state === 'empty') await page.getByText('표시할 영화가 없어요.').first().waitFor();
    else await page.getByRole('button', { name: '다시 시도', exact: true }).first().waitFor();
    const count = state === 'loading' ? await page.locator('[aria-busy="true"]').count() : state === 'error' ? await page.getByRole('button', { name: '다시 시도', exact: true }).count() : await page.getByText('표시할 영화가 없어요.', { exact: true }).count();
    check(`${state} 섹션 독립 상태`, count >= (state === 'empty' ? 6 : 8), count);
    if (state === 'error') {
      await page.getByRole('button', { name: '다시 시도', exact: true }).first().click();
      await page.locator('#popular').getByRole('button', { name: '다시 시도', exact: true }).waitFor();
      check('오류 재시도 버튼', await page.getByRole('button', { name: '다시 시도', exact: true }).count() === 8);
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('http://localhost:3021');
  await ready();
  const mobile = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth, main: document.querySelector('main').scrollWidth, home: document.querySelector('main > div').getBoundingClientRect().width, header: document.querySelector('header').scrollWidth, scrollY }));
  check('390px 홈 본문 가로 넘침 없음', mobile.main === 390 && mobile.home === 358, mobile);
  check('초기 캐러셀 세로 스크롤 없음', mobile.scrollY === 0, mobile.scrollY);
  results.push({ name: '범위 밖 공통 헤더 넘침', pass: false, limitation: true, detail: mobile });
  return results;
}
