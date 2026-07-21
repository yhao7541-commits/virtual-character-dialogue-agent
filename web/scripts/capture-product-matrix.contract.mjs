import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import {
  BROWSER_CONTEXT_OPTIONS,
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
} from "./capture-product-matrix.mjs";

test("exports one deterministic 54-screenshot matrix", () => {
  assert.equal(validateMatrixDefinition(), 54);
  assert.equal(new Set(VIEWPORTS.map((viewport) => viewport.name)).size, VIEWPORTS.length);
  assert.equal(new Set(THEMES).size, THEMES.length);
  assert.equal(new Set(STATES).size, STATES.length);
  assert.deepEqual(BROWSER_CONTEXT_OPTIONS, {
    locale: "zh-CN",
    timezoneId: "Asia/Shanghai",
  });
  assert.equal(Number.isNaN(Date.parse(NOW)), false);
});

test("validates the externally served app identity", () => {
  assert.doesNotThrow(() =>
    validateBaseAppHtml(`<!doctype html>
      <html lang="zh-CN"><head><title>星夜低语 · AI 陪伴</title></head>
      <body><div id="root"></div><script type="module" src="/src/main.tsx?t=123"></script></body></html>`),
  );
  assert.throws(() => validateBaseAppHtml("<html><div id=\"root\"></div></html>"), /identity mismatch/);
});

test("runs every browser assertion required by a mobile waiting state", async () => {
  const calls = [];
  const assertions = Object.fromEntries(
    [
      "companionHeadingContrast",
      "keyboardFocus",
      "longContent",
      "minimumTouchTargets",
      "mobileDialog",
      "noHorizontalOverflow",
      "noUnexpectedApiRequests",
      "reducedMotion",
      "registrationLayout",
      "safeAreaContract",
      "stableWaitingCopy",
    ].map((name) => [name, async () => {
      calls.push(name);
      return name === "companionHeadingContrast" ? 15 : undefined;
    }]),
  );

  const contrast = await runVisualAssertions(
    {
      fixture: { user: { companion_name: "晚星" } },
      page: {},
      pageErrors: [],
      state: "waiting",
      theme: "dark",
      unexpectedApiRequests: [],
      viewport: { name: "390x844", width: 390 },
    },
    assertions,
  );

  assert.equal(contrast, 15);
  assert.deepEqual(calls, [
    "noUnexpectedApiRequests",
    "noHorizontalOverflow",
    "minimumTouchTargets",
    "keyboardFocus",
    "safeAreaContract",
    "companionHeadingContrast",
    "mobileDialog",
    "reducedMotion",
    "stableWaitingCopy",
  ]);
});

test("records an unknown API method and path and fails the run", async () => {
  const unexpected = [];
  let fulfilled = false;
  const route = {
    fulfill: async () => {
      fulfilled = true;
    },
    request: () => ({
      method: () => "PATCH",
      url: () => "http://127.0.0.1:5173/api/v1/unexpected?source=contract",
    }),
  };

  await fulfillApiRoute(route, {}, [], unexpected);
  assert.equal(fulfilled, true);
  assert.deepEqual(unexpected, ["PATCH /api/v1/unexpected?source=contract"]);
  assert.throws(() => assertNoUnexpectedApiRequests(unexpected), /Unexpected API requests/);

  const result = spawnSync(process.execPath, [
    fileURLToPath(new URL("./capture-product-matrix.mjs", import.meta.url)),
    "--self-test-unknown-route",
  ], { encoding: "utf8" });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Unexpected API requests: PATCH \/api\/v1\/unexpected/);
});

test("removes transient focus and motion only after browser assertions", async () => {
  let blurred = false;
  let injectedCss = "";
  let fontsReadyWasAwaited = false;
  const page = {
    addStyleTag: async ({ content }) => {
      injectedCss = content;
    },
    evaluate: async () => {
      fontsReadyWasAwaited = true;
    },
    locator: () => ({
      evaluateAll: async (callback) => {
        callback([{ blur: () => { blurred = true; } }]);
      },
    }),
  };

  await stabilizeScreenshot(page);

  assert.equal(blurred, true);
  assert.equal(fontsReadyWasAwaited, true);
  assert.match(injectedCss, /animation: none !important/);
  assert.match(injectedCss, /caret-color: transparent !important/);
  assert.match(injectedCss, /transition: none !important/);
});
