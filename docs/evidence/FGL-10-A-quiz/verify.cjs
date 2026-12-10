const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.QUIZ_BASE_URL || 'http://localhost:3110';
const evidence = __dirname;
const checks = [];

// 실제 프로덕션 페이지를 조작하고 응답과 화면을 함께 검증한다.
async function main() {
  const browser = await chromium.launch({ headless: true, channel: 'chrome' });
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let accept = true;
  let dialogs = 0;
  page.on('dialog', async dialog => { dialogs++; await (accept ? dialog.accept() : dialog.dismiss()); });
  const requests = [];
  page.on('request', request => {
    if (request.url().includes('/api/quiz-mock/')) requests.push({ method: request.method(), url: new URL(request.url()).pathname, body: request.postDataJSON() });
  });
  const shot = async name => {
    await page.waitForFunction(() => Array.from(document.querySelectorAll('section[aria-label="영화 퀴즈"] button')).every(button => button.disabled || Number(getComputedStyle(button).opacity) > 0.99));
    await page.screenshot({ path: path.join(evidence, `${name}.jpg`), type: 'jpeg', quality: 87 }); };
  const check = (name, detail = {}) => { checks.push({ name, ...detail }); };
  const open = async state => {
    accept = true;
    await page.goto(`${base}/quiz?quiz_mock=1${state ? `&quiz_mock_state=${state}` : ''}`);
    await page.getByRole('button', { name: '게임 시작', exact: true }).waitFor();
  };
  const start = async (genre = false) => {
    if (genre) await page.getByLabel('퀴즈 장르 선택', { exact: true }).selectOption('878');
    const waiting = page.waitForResponse(r => /\/quiz\/sessions\?/.test(r.url()) && r.request().method() === 'POST');
    await page.getByRole('button', { name: '게임 시작', exact: true }).click();
    const response = await waiting;
    assert.equal(response.status(), 201);
    const session = await response.json();
    assert.equal(session.questions.length, 5);
    for (const q of session.questions) {
      assert.equal(q.options.length, 4);
      assert.equal(q.correct_option_id, undefined);
      assert.equal(q.explanation, undefined);
    }
    assert.deepEqual(response.request().postDataJSON(), genre ? { mode: 'genre', genre_id: 878 } : { mode: 'all' });
    await page.getByRole('radio').first().waitFor();
    return session;
  };
  const noOverflow = async () => assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  // 두 화면 폭에서 전체와 장르 모드를 각각 완주한다.
  for (const [label, width, height] of [['desktop', 1920, 1080], ['mobile', 390, 844]]) {
    await page.setViewportSize({ width, height });
    for (const genre of [false, true]) {
      await open();
      await noOverflow();
      if (!genre) await shot(`${label}-start`);
      const session = await start(genre);
      assert.equal(await page.getByRole('button', { name: '정답 제출', exact: true }).isDisabled(), true);
      const answerIndices = [0, 2, 1, 3, 0];
      const answerStart = requests.filter(r => r.url.endsWith('/answers')).length;
      for (let i = 0; i < 5; i++) {
        const radios = page.getByRole('radio');
        assert.equal(await radios.count(), 4);
        assert.equal(await page.locator('#quiz-question').innerText(), session.questions[i].text);
        if (i === 0 && !genre) {
          await page.keyboard.press('Tab');
          assert.equal(await page.evaluate(() => document.activeElement.type), 'radio');
          await page.keyboard.press('ArrowDown');
          assert.equal(await radios.nth(1).isChecked(), true);
          const outline = await radios.nth(1).evaluate(e => getComputedStyle(e.closest('label')).outlineStyle);
          assert.equal(outline, 'solid');
        }
        await radios.nth(answerIndices[i]).check();
        await page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).find(button => button.textContent === '정답 제출')?.disabled);
        if (i === 0 && !genre) { await page.evaluate(() => scrollTo(0, 0)); await shot(`${label}-question`); }
        const pending = page.waitForResponse(r => r.url().includes('/answers'));
        await page.getByRole('button', { name: '정답 제출', exact: true }).click();
        const response = await pending;
        assert.equal(response.status(), 200);
        const feedback = await response.json();
        assert.equal(feedback.question_id, session.questions[i].id);
        assert.equal(feedback.next_question_number, i === 4 ? null : i + 2);
        assert.equal(feedback.completed, i === 4);
        await page.getByText(feedback.explanation, { exact: true }).waitFor();
        assert.equal(await radios.first().isDisabled(), true);
        if (i === 0 && !genre) { await page.evaluate(() => scrollTo(0, 0)); await shot(`${label}-feedback`); }
        const next = page.getByRole('button', { name: i === 4 ? '결과 보기' : '다음 문제', exact: true });
        await next.click();
      }
      await page.getByRole('heading', { name: 'QUIZ RESULT.' }).waitFor();
      assert.equal(await page.getByRole('heading', { name: '5문제 중 4문제 정답' }).count(), 1);
      assert.equal(await page.getByText('시네마 마니아', { exact: true }).count(), 1);
      assert.equal(await page.locator('details').count(), 5);
      assert.equal(requests.filter(r => r.url.endsWith('/answers')).length - answerStart, 5);
      for (let i = 0; i < 5; i++) {
        await page.locator('summary').nth(i).click();
        assert.equal(await page.locator('details').nth(i).getAttribute('open'), '');
        assert.equal(await page.locator('details').nth(i).locator('p').count(), 3);
        await page.locator('summary').nth(i).click();
      }
      await noOverflow();
      await page.evaluate(() => scrollTo(0, 0));
      await shot(`${label}-result${genre ? '-genre' : ''}`);
      check(`${label}-${genre ? 'genre' : 'all'}-complete`, { score: 4, total: 5, submissions: 5, reviews: 5 });
      if (!genre) check(`${label}-keyboard-focus-and-disabled`);
      await page.getByRole('button', { name: '다시 하기', exact: true }).click();
      await page.getByRole('button', { name: '게임 시작', exact: true }).waitFor();
    }
    // 충돌과 만료는 기존 답을 바꾸지 않고 새 게임을 안내한다.
    for (const state of ['ALREADY_ANSWERED', 'QUIZ_OUT_OF_ORDER', '410']) {
      await open(state); await start(); await page.getByRole('radio').first().check();
      const pending = page.waitForResponse(r => r.url().includes('/answers'));
      await page.getByRole('button', { name: '정답 제출', exact: true }).click();
      assert.equal((await pending).status(), state === '410' ? 410 : 409);
      await page.locator('section[aria-label="영화 퀴즈"]').getByRole('alert').waitFor();
      assert.equal(await page.getByRole('button', { name: '정답 제출', exact: true }).isDisabled(), true);
      await shot(`${label}-error-${state}`);
      await page.getByRole('button', { name: '새 게임 준비', exact: true }).click();
      await page.getByRole('button', { name: '게임 시작', exact: true }).waitFor();
      check(`${label}-${state}-restart`);
    }
    // 생성 오류는 Retry-After를 지키고 503 뒤 같은 설정으로 재시도한다.
    for (const state of ['429', '503']) {
      await open(state);
      await page.getByRole('button', { name: '게임 시작', exact: true }).click();
      await page.locator('section[aria-label="영화 퀴즈"]').getByRole('alert').waitFor();
      if (state === '429') {
        await page.getByText('3초 후 다시 시도할 수 있어요.', { exact: true }).waitFor();
        assert.equal(await page.getByRole('button', { name: '다시 시도', exact: true }).isDisabled(), true);
      }
      await shot(`${label}-error-${state}`);
      await page.route('**/api/quiz-mock/quiz/sessions?*', async route => {
        const url = new URL(route.request().url()); url.searchParams.delete('quiz_mock_state');
        await route.continue({ url: url.toString() });
      });
      await page.getByRole('button', { name: '다시 시도', exact: true }).click();
      await page.getByRole('radio').first().waitFor();
      await page.unroute('**/api/quiz-mock/quiz/sessions?*');
      check(`${label}-${state}-retry`);
    }
    // 실제 링크 이동 취소와 확정을 구분하고 KINO 버튼은 진행을 유지한다.
    await open(); const session = await start();
    const deletesBefore = requests.filter(r => r.method === 'DELETE').length;
    const dialogsBefore = dialogs;
    await page.getByRole('button', { name: '키노 AI 열기' }).click();
    await page.getByRole('button', { name: '키노 AI 열기' }).click();
    assert.equal(dialogs, dialogsBefore);
    assert.equal(requests.filter(r => r.method === 'DELETE').length, deletesBefore);
    assert.equal(await page.locator('#quiz-question').innerText(), session.questions[0].text);
    check(`${label}-kino-launcher-keeps-session`);
    accept = false;
    await page.getByRole('link', { name: '홈', exact: true }).click();
    assert.match(page.url(), /\/quiz/);
    assert.equal(requests.filter(r => r.method === 'DELETE').length, deletesBefore);
    await shot(`${label}-leave-cancelled`);
    accept = true;
    const deletion = page.waitForResponse(r => r.request().method() === 'DELETE' && r.url().includes(session.session_id));
    await page.getByRole('link', { name: '홈', exact: true }).click();
    assert.equal((await deletion).status(), 204);
    await page.waitForURL(`${base}/`);
    check(`${label}-leave-confirm-delete`, { cancelledWithoutDelete: true, deleteStatus: 204 });
  }
  // 503을 제출과 결과에도 주입해 선택과 마지막 피드백 보존을 검증한다.
  await page.setViewportSize({ width: 1920, height: 1080 });
  for (const state of ['answer503', 'result503', 'QUIZ_NOT_COMPLETE']) {
    await open(state); await start();
    const count = state === 'answer503' ? 1 : 5;
    for (let i = 0; i < count; i++) {
      await page.getByRole('radio').first().check();
      await page.getByRole('button', { name: '정답 제출', exact: true }).click();
      if (state === 'answer503') break;
      await page.getByRole('button', { name: i === 4 ? '결과 보기' : '다음 문제', exact: true }).click();
    }
    await page.locator('section[aria-label="영화 퀴즈"]').getByRole('alert').waitFor();
    await shot(`desktop-error-${state}`);
    if (state === 'answer503') assert.equal(await page.getByRole('radio').first().isChecked(), true);
    await page.route('**/api/quiz-mock/quiz/sessions/**', async route => {
      const url = new URL(route.request().url()); url.searchParams.delete('quiz_mock_state');
      await route.continue({ url: url.toString() });
    });
    if (state === 'QUIZ_NOT_COMPLETE') {
      await page.getByRole('button', { name: '새 게임 준비', exact: true }).click();
      await page.getByRole('button', { name: '게임 시작', exact: true }).waitFor();
    } else {
      await page.getByRole('button', { name: '다시 시도', exact: true }).click();
      await page.getByRole('button', { name: state === 'answer503' ? '다음 문제' : '다시 하기', exact: true }).waitFor();
    }
    await page.unroute('**/api/quiz-mock/quiz/sessions/**');
    check(`${state}-recovery`);
  }
  // 긴 문장과 보기에서도 가로 스크롤이 생기지 않아야 한다.
  for (const [label, width, height] of [['desktop', 1920, 1080], ['mobile', 390, 844]]) {
    await page.setViewportSize({ width, height }); await open('long'); await start();
    await page.getByRole('radio').first().check(); await noOverflow();
    await shot(`${label}-long-text`); check(`${label}-long-text-wrap`);
  }
  // 브라우저 뒤로 가기와 새로고침을 별도로 검증한다.
  await page.goto(base); await page.getByRole('link', { name: '게임', exact: true }).click(); await page.waitForURL(`${base}/quiz`); await page.evaluate(() => history.replaceState(null, '', '/quiz?quiz_mock=1')); await page.waitForFunction(() => document.querySelector('#quiz-genre')?.options.length === 20); await start();
  const beforeBack = requests.filter(r => r.method === 'DELETE').length;
  accept = false; await page.evaluate(() => history.back()); assert.match(page.url(), /\/quiz/);
  assert.equal(requests.filter(r => r.method === 'DELETE').length, beforeBack);
  accept = true; const backDelete = page.waitForResponse(r => r.request().method() === 'DELETE');
  await page.evaluate(() => history.back()); assert.equal((await backDelete).status(), 204); await page.waitForURL(`${base}/`);
  check('browser-back-cancel-confirm-delete');
  await open(); const refreshed = await start();
  await page.reload();
  await page.getByRole('button', { name: '게임 시작', exact: true }).waitFor();
  assert.equal((await context.request.get(`${base}/api/quiz-mock/quiz/sessions/${refreshed.session_id}/result?quiz_mock=1`)).status(), 410);
  await page.getByText('이전 게임이 중단되었어요. 진행 내용은 저장되지 않으니 새 게임을 시작해 주세요.', { exact: true }).waitFor();
  check('refresh-delete-and-restart-notice');
  // 모의 스위치 없는 경로와 일반 페이지는 실제 API 계약을 사용한다.
  assert.equal((await context.request.get(`${base}/api/quiz-mock/catalog/genres`)).status(), 404);
  const realPaths = [];
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url()); realPaths.push(url.pathname);
    if (url.pathname === '/api/catalog/genres') return route.fulfill({ status: 200, json: [{ id: 878, name: 'SF' }] });
    return route.fulfill({ status: 503, json: { error: { code: 'UPSTREAM_UNAVAILABLE' } } });
  });
  await page.goto(`${base}/quiz`); await page.getByRole('button', { name: '게임 시작', exact: true }).click();
  await page.locator('section[aria-label="영화 퀴즈"]').getByRole('alert').waitFor();
  assert(realPaths.includes('/api/game/quiz/sessions')); assert(realPaths.includes('/api/catalog/genres'));
  assert(!realPaths.some(p => p.includes('quiz-mock')));
  check('mock-opt-in-and-real-routing');
  assert.deepEqual(errors, []);
  check('no-uncaught-page-errors');
  const report = { checks: checks.length, passed: checks, pageErrors: errors, requests: requests.length };
  fs.writeFileSync(path.join(evidence, 'verification.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
  await browser.close();
}
main().catch(error => { console.error(error); process.exitCode = 1; });
