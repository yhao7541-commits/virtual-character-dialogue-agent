import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const BASE_URL = process.env.VISUAL_QA_BASE_URL ?? "http://127.0.0.1:5173";
const OUTPUT_ROOT = path.resolve(import.meta.dirname, "../../artifacts/visual-qa");
const VIEWPORTS = [
  { name: "390x844", width: 390, height: 844 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "1440x900", width: 1440, height: 900 },
];
const THEMES = ["light", "dark"];
const STATES = [
  "auth",
  "onboarding",
  "empty",
  "waiting",
  "queued",
  "failed",
  "rename",
  "memory",
  "follow-up",
];

const ACCOUNT_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";
const FOLLOW_UP_ID = "33333333-3333-4333-8333-333333333333";
const PROPOSAL_ID = "44444444-4444-4444-8444-444444444444";
const LONG_NAME = "夜航星河温柔守望慢慢倾听陪你走过今夜呀呀";
const LONG_MESSAGE =
  "今天发生了很多事情，我一时不知道从哪里说起，但想先把这段很长的心情完整留下来：从早上的匆忙，到傍晚终于停下来时的疲惫，再到现在仍然想找一个安静的地方慢慢整理。";
const NOW = "2026-07-21T20:30:00.000Z";
const BROWSER_CONTEXT_OPTIONS = { locale: "zh-CN", timezoneId: "Asia/Shanghai" };
const minimumHeadingContrast = { light: Number.POSITIVE_INFINITY, dark: Number.POSITIVE_INFINITY };

async function main() {
  await assertBaseAppIdentity();
  await mkdir(OUTPUT_ROOT, { recursive: true });
  const browser = await chromium.launch();
  let captured = 0;

  try {
    for (const viewport of VIEWPORTS) {
      for (const theme of THEMES) {
        for (const state of STATES) {
          const context = await browser.newContext({
            ...BROWSER_CONTEXT_OPTIONS,
            colorScheme: theme,
            reducedMotion: "no-preference",
            viewport: { width: viewport.width, height: viewport.height },
          });
          const page = await context.newPage();
          const fixture = createFixture(state, theme);
          const pendingRequests = [];
          const unexpectedApiRequests = [];
          const pageErrors = [];
          page.on("pageerror", (error) => pageErrors.push(error.message));

          try {
            await page.clock.install({ time: new Date(NOW) });
            await page.clock.pauseAt(new Date(NOW));
            await seedBrowserState(page, fixture);
            await page.route("**/api/v1/**", (route) =>
              fulfillApiRoute(route, fixture, pendingRequests, unexpectedApiRequests),
            );
            await assertThemePrepaint(page, theme);
            await prepareVisualState(page, state);
            const headingContrast = await runVisualAssertions({
              fixture,
              page,
              pageErrors,
              state,
              theme,
              unexpectedApiRequests,
              viewport,
            });
            if (headingContrast !== null) {
              minimumHeadingContrast[theme] = Math.min(
                minimumHeadingContrast[theme],
                headingContrast,
              );
            }
            if (state === "auth" || state === "onboarding") {
              await page.evaluate(() => window.scrollTo(0, 0));
            }
            await stabilizeScreenshot(page);

            const directory = path.join(OUTPUT_ROOT, viewport.name, theme);
            await mkdir(directory, { recursive: true });
            await page.screenshot({
              animations: "disabled",
              path: path.join(directory, `${state}.png`),
            });
            captured += 1;
            process.stdout.write(`captured ${viewport.name}/${theme}/${state}\n`);
          } finally {
            await Promise.allSettled(pendingRequests.splice(0).map((release) => release()));
            await context.close();
          }
        }
      }
    }
  } finally {
    await browser.close();
  }

  if (captured !== VIEWPORTS.length * THEMES.length * STATES.length) {
    throw new Error(`Expected 54 screenshots, captured ${captured}`);
  }
  process.stdout.write(
    `minimum companion heading contrast: light ${minimumHeadingContrast.light.toFixed(2)}:1, dark ${minimumHeadingContrast.dark.toFixed(2)}:1\n`,
  );
  process.stdout.write(`visual QA matrix complete: ${captured} screenshots in ${OUTPUT_ROOT}\n`);
}

function createFixture(state, theme) {
  const complete = state !== "onboarding";
  const companionName = state === "rename" ? LONG_NAME : "晚星";
  const user = {
    id: ACCOUNT_ID,
    email: "qa@example.com",
    companion_name: complete ? companionName : null,
    support_preference: complete ? "listen" : null,
    onboarding_complete: complete,
  };
  const conversation = {
    id: CONVERSATION_ID,
    companion_id: "character_001",
    status: "active",
    last_message_at: null,
    created_at: NOW,
    updated_at: NOW,
  };
  const turns = [];
  if (state === "waiting" || state === "queued") {
    turns.push(outboxTurn("55555555-5555-4555-8555-555555555555", "我今天有点累。"));
  }
  if (state === "queued") {
    turns.push(outboxTurn("66666666-6666-4666-8666-666666666666", "还有一件事想慢慢告诉你。"));
  }
  if (state === "failed") {
    turns.push({
      ...outboxTurn("77777777-7777-4777-8777-777777777777", LONG_MESSAGE),
      companionNameAtDispatch: companionName,
      status: "failed",
    });
  }

  return {
    theme,
    state,
    user,
    conversation,
    outbox: { turns, recoveryDrafts: [] },
    proposals: state === "memory" ? [memoryProposal()] : [],
    dueFollowUps: state === "follow-up" ? [followUpMemory()] : [],
  };
}

function outboxTurn(requestId, message) {
  return {
    accountId: ACCOUNT_ID,
    conversationId: CONVERSATION_ID,
    requestId,
    message,
    createdAt: NOW,
    status: "queued",
  };
}

function memoryProposal() {
  return {
    id: PROPOSAL_ID,
    companion_id: "character_001",
    kind: "preference",
    content: "你希望在忙碌的一天结束后，先被安静地听见。",
    reason_code: "stated_preference",
    follow_up_at: "2026-07-24T20:00:00.000Z",
    status: "pending",
    created_at: NOW,
    resolved_at: null,
  };
}

function followUpMemory() {
  return {
    id: FOLLOW_UP_ID,
    companion_id: "character_001",
    kind: "future_event",
    content: "你提过这周要完成一次重要的汇报，现在准备得怎么样了？",
    follow_up_at: "2026-07-21T20:00:00.000Z",
    follow_up_status: "shown",
    follow_up_shown_at: NOW,
    follow_up_resolved_at: null,
    created_at: "2026-07-18T12:00:00.000Z",
    updated_at: NOW,
  };
}

async function seedBrowserState(page, fixture) {
  await page.addInitScript(
    ({ accountId, conversationId, fixture: value }) => {
      localStorage.setItem("companion-theme", value.theme);
      sessionStorage.clear();
      if (value.state === "auth") return;
      sessionStorage.setItem("companion.access_token", "visual-qa-token");
      sessionStorage.setItem("companion.user", JSON.stringify(value.user));
      if (value.outbox.turns.length) {
        const key = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
        sessionStorage.setItem(key, JSON.stringify(value.outbox));
        sessionStorage.setItem("companion.outbox.scopes", JSON.stringify([key]));
      }
    },
    { accountId: ACCOUNT_ID, conversationId: CONVERSATION_ID, fixture },
  );
}

async function fulfillApiRoute(route, fixture, pendingRequests, unexpectedApiRequests) {
  const request = route.request();
  const url = new URL(request.url());
  const method = request.method();

  if (method === "GET" && url.pathname === "/api/v1/me") {
    return json(route, fixture.user);
  }
  if (method === "GET" && url.pathname === "/api/v1/conversations/current") {
    return json(route, fixture.conversation);
  }
  if (
    method === "GET" &&
    url.pathname === `/api/v1/conversations/${CONVERSATION_ID}/messages`
  ) {
    return json(route, { items: [], next_cursor: null });
  }
  if (method === "GET" && url.pathname === "/api/v1/memory-proposals") {
    return json(route, { items: fixture.proposals, next_cursor: null });
  }
  if (method === "GET" && url.pathname === "/api/v1/follow-ups/due") {
    return json(route, { items: fixture.dueFollowUps, next_cursor: null });
  }
  if (method === "POST" && url.pathname === `/api/v1/follow-ups/${FOLLOW_UP_ID}/show`) {
    return json(route, followUpMemory());
  }
  if (method === "POST" && url.pathname === "/api/v1/chat") {
    await new Promise((resolve) => {
      pendingRequests.push(async () => {
        await route.abort("aborted").catch(() => undefined);
        resolve();
      });
    });
    return;
  }
  unexpectedApiRequests.push(`${method} ${url.pathname}${url.search}`);
  return route.fulfill({
    body: JSON.stringify({ detail: "visual_qa_fixture_not_found" }),
    contentType: "application/json",
    status: 404,
  });
}

async function runVisualAssertions(
  { fixture, page, pageErrors, state, theme, unexpectedApiRequests, viewport },
  assertions = DEFAULT_ASSERTIONS,
) {
  const label = `${viewport.name}/${theme}/${state}`;
  await assertions.noUnexpectedApiRequests(unexpectedApiRequests);
  await assertions.noHorizontalOverflow(page, label);
  await assertions.minimumTouchTargets(page, label);
  await assertions.keyboardFocus(page, state);
  await assertions.safeAreaContract(page);
  let headingContrast = null;
  if (isChatState(state)) {
    headingContrast = await assertions.companionHeadingContrast(page);
  }
  if (viewport.width <= 720 && isChatState(state)) {
    await assertions.mobileDialog(page);
  }
  if (state === "waiting") {
    await assertions.reducedMotion(page);
  }
  if (state === "waiting" || state === "queued") {
    await assertions.stableWaitingCopy(page, fixture.user.companion_name);
  }
  if (state === "rename" || state === "failed") {
    await assertions.longContent(page, state);
  }
  if (state === "auth") {
    await assertions.registrationLayout(page);
  }
  if (pageErrors.length) {
    throw new Error(`Page errors: ${pageErrors.join(" | ")}`);
  }
  return headingContrast;
}

function assertNoUnexpectedApiRequests(requests) {
  if (requests.length) {
    throw new Error(`Unexpected API requests: ${requests.join(", ")}`);
  }
}

function json(route, body, status = 200) {
  return route.fulfill({ body: JSON.stringify(body), contentType: "application/json", status });
}

async function assertThemePrepaint(page, theme) {
  await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
  const observed = await page.evaluate(() => document.documentElement.dataset.theme ?? null);
  if (observed !== theme) {
    throw new Error(`Theme prepaint mismatch: expected ${theme}, received ${observed}`);
  }
}

async function prepareVisualState(page, state) {
  if (state === "auth") {
    await page.getByRole("heading", { name: "欢迎回来" }).waitFor();
    return;
  }
  if (state === "onboarding") {
    await page.getByRole("heading", { name: "认识你的陪伴者" }).waitFor();
    await page.getByLabel("给你的陪伴者起个名字").fill("晚星");
    return;
  }

  await page.getByRole("textbox", { name: /给.+发消息/ }).waitFor();
  if (state === "waiting") {
    await page.locator(".companion-waiting-bubble").waitFor();
  } else if (state === "queued") {
    await page.locator(".companion-waiting-bubble").waitFor();
    await page.getByText("排队中", { exact: true }).waitFor();
  } else if (state === "failed") {
    await page.locator(".failed-turn").waitFor();
  } else if (state === "rename") {
    await page.getByRole("button", { name: "修改角色名字" }).click();
    await page.locator(".companion-name-editor input").waitFor();
  } else if (state === "memory") {
    await page.locator(".memory-proposal-card").waitFor();
  } else if (state === "follow-up") {
    await page.locator(".follow-up-card").waitFor();
  } else {
    await page.getByRole("heading", { name: "还没有消息" }).waitFor();
  }
}

async function assertNoHorizontalOverflow(page, label) {
  const overflow = await page.evaluate(() => ({
    body: document.body.scrollWidth - document.body.clientWidth,
    document: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  }));
  if (overflow.body > 1 || overflow.document > 1) {
    throw new Error(`${label} has horizontal overflow: ${JSON.stringify(overflow)}`);
  }
}

async function assertMinimumTouchTargets(page, label) {
  const failures = await page.evaluate(() => {
    const selector = [
      "[data-product-shell] button",
      "[data-product-shell] a[href]",
      "[data-product-shell] input:not([type='hidden'])",
      "[data-product-shell] textarea",
      "[data-product-shell] select",
    ].join(",");
    return [...document.querySelectorAll(selector)].flatMap((element) => {
      if (!(element instanceof HTMLElement) || element.offsetParent === null) return [];
      const target =
        element instanceof HTMLInputElement && ["radio", "checkbox"].includes(element.type)
          ? element.closest("label") ?? element
          : element;
      const rect = target.getBoundingClientRect();
      return rect.width + 0.5 < 44 || rect.height + 0.5 < 44
        ? [`${element.tagName.toLowerCase()}[${element.getAttribute("aria-label") ?? element.textContent?.trim() ?? ""}] ${rect.width.toFixed(1)}x${rect.height.toFixed(1)}`]
        : [];
    });
  });
  if (failures.length) {
    throw new Error(`${label} has touch targets below 44px: ${failures.join(", ")}`);
  }
}

async function assertKeyboardFocus(page, state) {
  if (state !== "rename") {
    await page.locator(":focus").evaluateAll((items) => items.forEach((item) => item.blur()));
  }
  await page.keyboard.press("Tab");
  const focus = await page.evaluate(() => {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement) || active === document.body) return null;
    const styled = active.matches("input[type='radio'], input[type='checkbox']")
      ? active.closest("label") ?? active
      : active;
    const style = getComputedStyle(styled);
    const activeStyle = getComputedStyle(active);
    const rect = styled.getBoundingClientRect();
    return {
      height: rect.height,
      hasVisibleRing:
        style.outlineStyle !== "none" ||
        activeStyle.outlineStyle !== "none" ||
        style.boxShadow !== "none" ||
        activeStyle.boxShadow !== "none",
      tag: active.tagName,
      width: rect.width,
    };
  });
  if (!focus || focus.width <= 0 || focus.height <= 0 || !focus.hasVisibleRing) {
    throw new Error(`Keyboard focus is not visibly represented in ${state}: ${JSON.stringify(focus)}`);
  }
  await page.evaluate(() => (document.activeElement instanceof HTMLElement ? document.activeElement.blur() : undefined));
}

async function assertMobileDialog(page) {
  const menu = page.getByRole("button", { name: "打开导航菜单" });
  await menu.click();
  const dialog = page.getByRole("dialog", { name: "产品导航菜单" });
  await dialog.waitFor();
  const isTopLayerModal = await dialog.evaluate((element) => element.matches(":modal"));
  if (!isTopLayerModal) throw new Error("Mobile navigation dialog is not in the browser top layer");

  for (let index = 0; index < 10; index += 1) {
    await page.keyboard.press("Tab");
    const contained = await dialog.evaluate(
      (element) => document.activeElement !== null && element.contains(document.activeElement),
    );
    if (!contained) {
      const active = await page.evaluate(() => ({
        ariaLabel: document.activeElement?.getAttribute("aria-label"),
        tag: document.activeElement?.tagName,
        text: document.activeElement?.textContent?.trim().slice(0, 40),
      }));
      throw new Error(`Keyboard focus escaped the native mobile dialog at step ${index + 1}: ${JSON.stringify(active)}`);
    }
  }

  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  const restored = await menu.evaluate((element) => document.activeElement === element);
  if (!restored) throw new Error("Mobile navigation did not restore focus to its trigger");
}

async function assertReducedMotion(page) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const mediaMatches = await page.evaluate(() =>
    window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  if (!mediaMatches) throw new Error("Browser did not activate reduced-motion emulation");
  const animations = await page.locator(".companion-waiting-bubble").evaluate((bubble) =>
    [...bubble.querySelectorAll("*")].map((element) => ({
      duration: getComputedStyle(element).animationDuration,
      name: getComputedStyle(element).animationName,
    })),
  );
  if (animations.some(({ duration, name }) => name !== "none" && duration !== "0s" && duration !== "0.01ms")) {
    throw new Error(`Reduced motion left a waiting animation active: ${JSON.stringify(animations)}`);
  }
  await page.emulateMedia({ reducedMotion: "no-preference" });
}

async function assertStableWaitingCopy(page, companionName) {
  const copy = await page.locator(".companion-waiting-bubble__copy").first().textContent();
  const expected = `${companionName}在认真听`;
  if (copy !== expected) {
    throw new Error(`Waiting copy is not deterministic: expected ${expected}, received ${copy}`);
  }
}

async function assertLongContent(page, state) {
  const selector = state === "rename" ? ".companion-name-editor" : ".failed-turn";
  const overflow = await page.locator(selector).evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
  }));
  if (overflow.scrollWidth > overflow.clientWidth + 1) {
    throw new Error(`${state} long content overflows its container: ${JSON.stringify(overflow)}`);
  }
}

async function assertSafeAreaContract(page) {
  const hasSafeAreaRule = await page.evaluate(() =>
    [...document.styleSheets].some((sheet) => {
      try {
        return [...sheet.cssRules].some((rule) => rule.cssText.includes("safe-area-inset-bottom"));
      } catch {
        return false;
      }
    }),
  );
  if (!hasSafeAreaRule) throw new Error("Product CSS has no safe-area-inset-bottom rule");
}

async function assertCompanionHeadingContrast(page) {
  const colors = await page.locator(".companion-header").evaluate((header) => {
    const heading = header.querySelector(".companion-name-heading h1, .companion-name-editor input");
    if (!(heading instanceof HTMLElement)) throw new Error("Companion heading is unavailable");
    const probe = document.createElement("span");
    probe.style.color = "var(--text)";
    header.append(probe);
    const expected = getComputedStyle(probe).color;
    probe.remove();
    const actual = getComputedStyle(heading).color;
    const background = heading instanceof HTMLInputElement
      ? getComputedStyle(heading).backgroundColor
      : getComputedStyle(header).backgroundColor;
    const canvas = document.createElement("canvas");
    canvas.width = 1;
    canvas.height = 1;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context) throw new Error("Canvas context is unavailable");
    const luminance = (color) => {
      context.clearRect(0, 0, 1, 1);
      context.fillStyle = color;
      context.fillRect(0, 0, 1, 1);
      const channels = [...context.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(
        (channel) => channel / 255,
      );
      const linear = channels.map((channel) =>
        channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
      );
      return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
    };
    const [lighter, darker] = [luminance(actual), luminance(background)].sort((a, b) => b - a);
    return { actual, background, contrast: (lighter + 0.05) / (darker + 0.05), expected };
  });
  if (colors.actual !== colors.expected) {
    throw new Error(`Companion heading does not use the theme text color: ${JSON.stringify(colors)}`);
  }
  if (colors.contrast < 4.5) {
    throw new Error(`Companion heading contrast is below 4.5:1: ${JSON.stringify(colors)}`);
  }
  return colors.contrast;
}

async function assertRegistrationLayout(page) {
  await page.getByRole("button", { name: "创建账户" }).click();
  await page.getByRole("heading", { name: "创建账户" }).waitFor();
  await assertNoHorizontalOverflow(page, "registration");
  await assertMinimumTouchTargets(page, "registration");
  await page.getByRole("button", { name: "返回登录" }).click();
  await page.getByRole("heading", { name: "欢迎回来" }).waitFor();
}

async function stabilizeScreenshot(page) {
  await page.locator(":focus").evaluateAll((items) => items.forEach((item) => item.blur()));
  await page.addStyleTag({
    content: `
      *, *::before, *::after {
        animation: none !important;
        caret-color: transparent !important;
        transition: none !important;
      }
    `,
  });
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
}

function isChatState(state) {
  return !["auth", "onboarding"].includes(state);
}

function validateMatrixDefinition() {
  const dimensions = [
    ["viewport", VIEWPORTS.map((viewport) => viewport.name)],
    ["theme", THEMES],
    ["state", STATES],
  ];
  for (const [label, values] of dimensions) {
    if (new Set(values).size !== values.length) {
      throw new Error(`Visual QA ${label} values must be unique`);
    }
  }
  const size = VIEWPORTS.length * THEMES.length * STATES.length;
  if (size !== 54) throw new Error(`Visual QA matrix must contain 54 screenshots, received ${size}`);
  return size;
}

function validateBaseAppHtml(html) {
  const required = [
    '<html lang="zh-CN">',
    "<title>星夜低语 · AI 陪伴</title>",
    '<div id="root"></div>',
  ];
  const missing = required.filter((marker) => !html.includes(marker));
  if (!/src="\/src\/main\.tsx(?:\?[^\"]*)?"/.test(html)) missing.push('src="/src/main.tsx"');
  if (missing.length) throw new Error(`Base app identity mismatch: missing ${missing.join(", ")}`);
}

async function assertBaseAppIdentity() {
  let response;
  try {
    response = await fetch(BASE_URL, { signal: AbortSignal.timeout(5_000) });
  } catch (error) {
    throw new Error(
      `Visual QA requires an external Vite server at ${BASE_URL}. Start it with npm run dev; this script does not start or stop the server.`,
      { cause: error },
    );
  }
  if (!response.ok) {
    throw new Error(`External Vite health check failed at ${BASE_URL}: HTTP ${response.status}`);
  }
  validateBaseAppHtml(await response.text());
}

const DEFAULT_ASSERTIONS = {
  companionHeadingContrast: assertCompanionHeadingContrast,
  keyboardFocus: assertKeyboardFocus,
  longContent: assertLongContent,
  minimumTouchTargets: assertMinimumTouchTargets,
  mobileDialog: assertMobileDialog,
  noHorizontalOverflow: assertNoHorizontalOverflow,
  noUnexpectedApiRequests: assertNoUnexpectedApiRequests,
  reducedMotion: assertReducedMotion,
  registrationLayout: assertRegistrationLayout,
  safeAreaContract: assertSafeAreaContract,
  stableWaitingCopy: assertStableWaitingCopy,
};

async function runUnknownRouteSelfTest() {
  const unexpectedApiRequests = [];
  const route = {
    fulfill: async () => undefined,
    request: () => ({ method: () => "PATCH", url: () => "http://127.0.0.1:5173/api/v1/unexpected" }),
  };
  await fulfillApiRoute(route, createFixture("empty", "light"), [], unexpectedApiRequests);
  assertNoUnexpectedApiRequests(unexpectedApiRequests);
}

export {
  BASE_URL,
  BROWSER_CONTEXT_OPTIONS,
  DEFAULT_ASSERTIONS,
  NOW,
  STATES,
  THEMES,
  VIEWPORTS,
  assertNoUnexpectedApiRequests,
  fulfillApiRoute,
  runVisualAssertions,
  stabilizeScreenshot,
  validateBaseAppHtml,
  validateMatrixDefinition,
};

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  if (process.argv.includes("--self-test-unknown-route")) await runUnknownRouteSelfTest();
  else {
    validateMatrixDefinition();
    await main();
  }
}
