async (page) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('http://localhost:3021');
  await page.getByRole('button', { name: '패스트 라이브즈 펼치기', exact: true }).waitFor();
  await page.getByRole('button', { name: '패스트 라이브즈 펼치기', exact: true }).click();
  await page.getByRole('button', { name: 'OTT 1곳 더 보기', exact: true }).waitFor();
  // 아래쪽 이미지도 먼저 불러와 전체 캡처의 빈 이미지 영역을 줄인다.
  for (const id of ['popular', 'my-ott', 'trending', 'taste', 'now-playing', 'upcoming', 'artists', 'genres', 'classics', 'curation']) {
    await page.locator(`#${id}`).scrollIntoViewIfNeeded();
    await page.waitForTimeout(180);
  }
  await page.evaluate(() => scrollTo(0, 0));
  await page.addStyleTag({ content: 'nextjs-portal { display: none !important; }' });
  await page.waitForFunction(() => [...document.querySelectorAll('#popular img, #my-ott img')].filter(img => img.getBoundingClientRect().left < innerWidth).every(img => img.complete && img.naturalWidth > 0));
  const measurements = await page.evaluate(() => {
    const rect = (selector, text = false) => {
      const el = document.querySelector(selector);
      let box = el.getBoundingClientRect();
      if (text) { const range = document.createRange(); range.selectNodeContents(el); box = range.getBoundingClientRect(); }
      return Object.fromEntries(['x', 'y', 'width', 'height'].map(key => [key, Math.round(box[key] * 1000) / 1000]));
    };
    return {
      heading: rect('#popular h1', true),
      firstPoster: rect('#popular li[data-index="0"] button > div'),
      expandedCard: rect('#popular li[data-expanded="true"] > div'),
      expandedPoster: rect('#popular li[data-expanded="true"] a > div'),
      infoTitle: rect('#popular h3', true),
      previous: rect('button[aria-label="이전 작품"]'),
      next: rect('button[aria-label="다음 작품"]'),
      ottSection: rect('#my-ott'),
      ottTitle: rect('#my-ott h2', true),
      filters: rect('#my-ott [aria-label="OTT 필터"]'),
      ottCard: rect('#my-ott [data-movie-id]'),
      ottPoster: rect('#my-ott [data-movie-id] a > div'),
      trending: rect('#trending'), taste: rect('#taste'), nowPlaying: rect('#now-playing'),
      upcoming: rect('#upcoming'), artists: rect('#artists'), genres: rect('#genres'),
      classics: rect('#classics'), curation: rect('#curation'), footer: rect('main footer'),
      navX: [...document.querySelectorAll('header nav a')].map(el => el.getBoundingClientRect().x),
      documentWidth: document.documentElement.scrollWidth,
    };
  });
  await page.screenshot({ path: 'docs/evidence/FGL-05-figma/implemented-1920.png', scale: 'css' });
  await page.screenshot({ path: 'docs/evidence/FGL-05-figma/implemented-full-1920.png', scale: 'css', fullPage: true });
  await page.getByRole('button', { name: 'OTT 구독 추가', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'prime video', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '적용', exact: true }).click();
  await page.locator('#my-ott [data-movie-id]').first().waitFor();
  await page.screenshot({ path: 'docs/evidence/FGL-05-figma/prime-video-1920.png', scale: 'css' });
  return measurements;
}
