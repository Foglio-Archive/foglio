(async (page) => {
  const base = "http://localhost:3024";
  // 저장소 루트에서 실행하는 기준의 상대 경로다.
  const directory = "docs/evidence/FGL-04-figma";
  const checks = [];
  const measurements = {};
  const consoleErrors = [];
  page.on("pageerror", (error) => consoleErrors.push(error.message));
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
    checks.push(name);
  };
  // 폰트와 이미지가 준비된 뒤 찍어 로딩 중 화면이 증적에 섞이지 않게 한다.
  const capture = async (name) => {
    await page.mouse.move(0, 0);
    await page.waitForFunction(() => ![...document.querySelectorAll('[aria-busy="true"]')].some((element) => element.checkVisibility()));
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].filter((image) => image.checkVisibility()).map((image) => image.decode().catch(() => {})));
    });
    check(await page.evaluate(() => [...document.images].filter((image) => image.checkVisibility()).every((image) => image.complete && image.naturalWidth > 0)), `${name}: images loaded`);
    await page.screenshot({ path: `${directory}/${name}.png`, fullPage: true, animations: "disabled", style: "nextjs-portal { display: none !important; }" });
  };
  const measure = async (name) => {
    measurements[name] = await page.evaluate(() => {
      const rect = (element) => {
        if (!element) return null;
        const { x, y, width, height } = element.getBoundingClientRect();
        return { x, y, width, height };
      };
      const textRect = (element) => {
        const range = document.createRange();
        range.selectNodeContents(element);
        return rect(range);
      };
      const visible = (selector) => [...document.querySelectorAll(selector)].filter((element) => element.checkVisibility());
      const heading = visible("h1")[0];
      return {
        title: textRect(heading), description: rect(heading.nextElementSibling),
        logo: rect(visible('a[aria-label="Foglio 홈"] img')[0]),
        fields: visible("label").map((label) => ({ label: label.textContent, rect: rect(label.nextElementSibling) })),
        choices: visible('[aria-pressed][aria-label]:not([aria-label^="비밀번호"])').map((button) => ({ label: button.getAttribute("aria-label"), rect: rect(button) })),
        buttons: visible('button[type="submit"], section > div:last-of-type > button').map((button) => ({ label: button.textContent, rect: rect(button) })),
        overflow: document.documentElement.scrollWidth > window.innerWidth,
      };
    });
  };
  const visible = async (text) => page.getByText(text, { exact: true }).waitFor();
  const sendOtp = async () => {
    await page.getByRole("button", { name: /^(인증 요청|재전송)$/ }).click();
    await page.waitForFunction(() => !document.querySelector('input[autocomplete="one-time-code"]').disabled);
  };
  const verifyOtp = async () => {
    await page.getByLabel("인증번호", { exact: true }).fill("123456");
    await page.getByRole("button", { name: "확인", exact: true }).click();
    await visible("이메일 인증을 완료했어요.");
  };

  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(base);
  const header = await page.evaluate(() => {
    const nav = document.querySelector("header nav");
    return { x: nav.getBoundingClientRect().x, gap: getComputedStyle(nav).gap, margin: getComputedStyle(nav).marginLeft, height: document.querySelector("header > div").getBoundingClientRect().height };
  });
  check(header.x === 375 && header.margin === "74px" && header.height === 96, "desktop stylesheet freshness");

  await page.goto(`${base}/login`);
  await capture("login-impl");
  await measure("login");
  check(await page.locator("header").count() === 0, "auth has no shared header");
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  await visible("이메일을 입력해 주세요.");
  await visible("비밀번호를 입력해 주세요.");
  check(await page.locator('[aria-invalid="true"]').count() === 2, "login required validation");
  check(await page.evaluate(() => [...document.querySelectorAll('[aria-invalid="true"]')].every((input) => {
    const message = document.getElementById(input.getAttribute("aria-describedby"));
    return message && message.getBoundingClientRect().top >= input.parentElement.getBoundingClientRect().bottom;
  })), "field errors below their inputs");
  await capture("login-validation");
  await page.getByLabel("이메일", { exact: true }).fill("wrong");
  await page.getByLabel("비밀번호", { exact: true }).fill("123");
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  await visible("이메일 형식을 확인해 주세요.");
  await visible("비밀번호는 8~64자로 입력해 주세요.");
  check(true, "login format validation");
  await page.getByLabel("이메일", { exact: true }).fill("missing@foglio.test");
  await page.getByLabel("비밀번호", { exact: true }).fill("foglio1234");
  await page.getByRole("button", { name: "비밀번호 표시" }).click();
  check(await page.getByLabel("비밀번호", { exact: true }).getAttribute("type") === "text", "password reveal");
  await page.getByRole("button", { name: "비밀번호 숨김" }).click();
  check(await page.getByLabel("비밀번호", { exact: true }).getAttribute("type") === "password", "password conceal");
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  check(await page.getByRole("button", { name: "로그인 중...", exact: true }).isDisabled(), "login loading prevents repeat submit");
  await visible("이메일 또는 비밀번호를 확인해 주세요.");
  check(true, "login failure message");
  await capture("login-failed");
  await page.getByLabel("이메일", { exact: true }).fill("  DEMO@foglio.test  ");
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  await page.waitForURL(`${base}/`);
  check(true, "existing account normalized login routes home");

  await page.goto(`${base}/register`);
  check(await page.getByLabel("인증번호", { exact: true }).isDisabled(), "OTP disabled before request");
  await capture("register-default");
  await page.getByRole("button", { name: "가입하기", exact: true }).click();
  await visible("이메일 인증을 먼저 완료해 주세요.");
  check(await page.getByLabel("인증번호", { exact: true }).getAttribute("aria-invalid") === "true", "OTP validation stays attached before request");
  await page.goto(`${base}/register`);
  await page.getByLabel("이메일", { exact: true }).fill("taken@foglio.test");
  await sendOtp();
  check(await page.getByRole("button", { name: /^재전송 \d+초$/ }).isDisabled(), "OTP resend cooldown disabled");
  check(/^0[45]:\d{2}$/.test(await page.locator('[aria-label^="남은 시간"]').innerText()), "OTP five minute timer");
  await capture("register-impl");
  await measure("register");
  await page.getByLabel("인증번호", { exact: true }).fill("000000");
  await page.getByRole("button", { name: "확인", exact: true }).click();
  await visible("인증번호가 맞지 않아요.");
  check(true, "OTP invalid code");
  await capture("register-otp-invalid");
  await verifyOtp();
  check(await page.getByRole("button", { name: "인증 완료", exact: true }).isDisabled(), "OTP verified state");
  await page.getByLabel("닉네임", { exact: true }).fill(" 김 ");
  await page.getByLabel("비밀번호", { exact: true }).fill("foglio1234");
  await page.getByLabel("비밀번호 확인", { exact: true }).fill("different1234");
  await page.getByRole("button", { name: "가입하기", exact: true }).click();
  await visible("닉네임은 2~20자로 입력해 주세요.");
  await visible("비밀번호가 일치하지 않아요.");
  check(true, "nickname trim and password confirm validation");
  await page.getByLabel("닉네임", { exact: true }).fill("영화기록자");
  await page.getByLabel("비밀번호 확인", { exact: true }).fill("foglio1234");
  await page.getByRole("button", { name: "가입하기", exact: true }).click();
  await visible("이미 가입된 이메일이에요.");
  check(true, "duplicate email error");
  await capture("register-duplicate");
  await page.getByLabel("이메일", { exact: true }).fill("new-viewer@foglio.test");
  check(await page.getByLabel("인증번호", { exact: true }).isDisabled() && await page.getByLabel("인증번호", { exact: true }).inputValue() === "", "email change resets proof and OTP");
  await sendOtp();
  await verifyOtp();
  await page.getByRole("button", { name: "가입하기", exact: true }).click();
  await page.waitForURL(`${base}/onboarding`);
  check(true, "registration routes onboarding");
  await capture("ott-impl");
  await measure("ott");
  check(await page.getByRole("group").locator("img").count() === 8, "all eight OTT logos present");
  const centers = await page.getByRole("group").evaluate((group) => [...group.querySelectorAll("button")].map((button) => {
    const children = [...button.children].map((child) => child.getBoundingClientRect());
    const left = Math.min(...children.map((rect) => rect.left));
    const right = Math.max(...children.map((rect) => rect.right));
    const rect = button.getBoundingClientRect();
    return { label: button.getAttribute("aria-label"), offset: Math.abs((left + right) / 2 - (rect.left + rect.right) / 2) };
  }));
  check(centers.every((center) => center.offset < 1), "every OTT logo and label group centered");
  const netflix = page.getByRole("button", { name: "넷플릭스", exact: true });
  const before = await netflix.boundingBox();
  await netflix.click();
  check(JSON.stringify(before) === JSON.stringify(await netflix.boundingBox()), "selection causes no layout shift");
  await page.getByRole("button", { name: "티빙", exact: true }).click();
  await page.keyboard.press("Tab");
  const focus = await page.evaluate(() => ({ outline: getComputedStyle(document.activeElement).outlineStyle, width: getComputedStyle(document.activeElement).outlineWidth }));
  check(focus.outline === "solid" && focus.width === "2px", "keyboard focus visible");
  await capture("ott-selected-focus");
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await capture("genre-impl");
  await measure("genre");
  check(await page.getByRole("group").getByRole("button").count() === 19, "all nineteen genres");
  check(await page.getByRole("button", { name: "공상과학", exact: true }).isVisible() && await page.getByRole("button", { name: "텔레비전 영화", exact: true }).isVisible(), "genre display names preserved");
  await page.getByRole("button", { name: "드라마", exact: true }).click();
  await page.getByRole("button", { name: "이전", exact: true }).click();
  check(await netflix.getAttribute("aria-pressed") === "true" && await page.getByRole("button", { name: "티빙", exact: true }).getAttribute("aria-pressed") === "true", "OTT choices preserved on back");
  await page.getByRole("button", { name: "다음", exact: true }).click();
  check(await page.getByRole("button", { name: "드라마", exact: true }).getAttribute("aria-pressed") === "true", "genre choice preserved");
  await page.getByRole("button", { name: "완료", exact: true }).click();
  check(await page.getByRole("group").locator("button:disabled").count() === 19, "saving disables all choices");
  await page.waitForURL(`${base}/`);
  check(true, "onboarding save routes home");
  // 뒤로 이동해 mock 로그인 상태를 유지한 채 빈 선택 완료도 확인한다.
  await page.goBack();
  await page.waitForURL(`${base}/onboarding`);
  check(await page.getByRole("button", { name: "완료", exact: true }).isEnabled(), "browser back clears saved loading state");
  await page.getByRole("button", { name: "이전", exact: true }).click();
  await netflix.click();
  await page.getByRole("button", { name: "건너뛰기", exact: true }).click();
  await page.getByRole("button", { name: "이전", exact: true }).click();
  check(await netflix.getAttribute("aria-pressed") === "false", "skip clears OTT selection");
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await page.getByRole("button", { name: "드라마", exact: true }).click();
  await page.getByRole("button", { name: "완료", exact: true }).click();
  await page.waitForURL(`${base}/`);
  check(true, "skip and empty selections complete to home");

  // 로그인 없는 저장 실패에서도 선택과 재시도 버튼을 유지한다.
  await page.goto(`${base}/onboarding`);
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await page.getByRole("button", { name: "드라마", exact: true }).click();
  await page.getByRole("button", { name: "완료", exact: true }).click();
  await visible("설정을 저장하지 못했어요. 다시 시도해 주세요.");
  check(await page.getByRole("button", { name: "완료", exact: true }).isEnabled() && await page.getByRole("button", { name: "드라마", exact: true }).getAttribute("aria-pressed") === "true", "save failure preserves selection and allows retry");
  await capture("onboarding-save-error");

  for (const width of [390, 768, 1024]) {
    await page.setViewportSize({ width, height: 844 });
    for (const [name, path] of [["login", "login"], ["register", "register"], ["ott", "onboarding"], ["genre", "onboarding"]]) {
      await page.goto(`${base}/${path}`);
      if (name === "genre") await page.getByRole("button", { name: "다음", exact: true }).click();
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${name} ${width}px no horizontal overflow`);
      if (width === 390) {
        await capture(`${name}-390`);
        if (name === "login") check(await page.locator('img[src*="auth-hero"]').isVisible() === false && await page.getByRole("link", { name: "Foglio 홈" }).last().isVisible(), "mobile hero hidden and logo visible");
      }
    }
  }

  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(`${base}/register`);
  await page.clock.install();
  await page.getByLabel("이메일", { exact: true }).fill("timer@foglio.test");
  await sendOtp();
  await page.clock.fastForward(61_000);
  check(await page.getByRole("button", { name: "재전송", exact: true }).isEnabled(), "resend enabled after 60 seconds");
  await page.clock.fastForward(240_000);
  await page.getByLabel("인증번호", { exact: true }).fill("123456");
  await page.getByRole("button", { name: "확인", exact: true }).click();
  await visible("인증번호가 만료됐어요. 인증번호를 다시 요청해 주세요.");
  check(true, "OTP expires after five minutes");
  await page.getByRole("button", { name: "재전송", exact: true }).click();
  await page.waitForFunction(() => /^05:00|04:59$/.test(document.querySelector('[aria-label^="남은 시간"]')?.textContent || ""));
  check(await page.getByLabel("인증번호", { exact: true }).inputValue() === "", "resend resets code and timer");
  check(consoleErrors.length === 0, "no browser runtime errors");
  return { passed: checks.length, checks, header, measurements, centers, consoleErrors };
})
