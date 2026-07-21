import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");

function tokenBlock(theme: "light" | "dark") {
  const selector =
    theme === "light"
      ? /:root,\s*:root\[data-theme="light"\]\s*\{([^}]+)\}/
      : /:root\[data-theme="dark"\]\s*\{([^}]+)\}/;
  const block = css.match(selector)?.[1];
  expect(block, `${theme} theme token block`).toBeTruthy();
  return block ?? "";
}

function declarations(block: string) {
  return Object.fromEntries(
    [...block.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [
      name,
      value.trim(),
    ]),
  );
}

function extractRule(source: string, selectors: string[]) {
  const selectorPattern = selectors
    .map((selector) => selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("\\s*,\\s*");
  const block = source.match(
    new RegExp(`(?:^|})\\s*${selectorPattern}\\s*\\{([^}]*)\\}`),
  )?.[1];
  expect(block, `${selectors.join(", ")} rule`).toBeTruthy();
  return block ?? "";
}

describe("Starry Night design token contract", () => {
  it("uses the approved fixed rem type scale", () => {
    const light = declarations(tokenBlock("light"));

    expect(light).toMatchObject({
      "--font-12": "0.75rem",
      "--font-14": "0.875rem",
      "--font-16": "1rem",
      "--font-18": "1.125rem",
      "--font-22": "1.375rem",
      "--font-28": "1.75rem",
    });
  });

  it("keeps the approved semantic OKLCH baselines", () => {
    const light = declarations(tokenBlock("light"));
    const dark = declarations(tokenBlock("dark"));

    expect(light).toMatchObject({
      "--bg": "oklch(0.97 0.012 275)",
      "--surface-1": "oklch(0.995 0.005 275)",
      "--surface-2": "oklch(0.94 0.018 275)",
      "--text": "oklch(0.25 0.035 275)",
      "--text-muted": "oklch(0.44 0.030 275)",
      "--placeholder": "oklch(0.44 0.030 275)",
      "--line": "oklch(0.84 0.025 275)",
      "--primary": "oklch(0.52 0.17 290)",
      "--on-primary": "oklch(0.98 0.010 290)",
      "--presence": "oklch(0.47 0.10 180)",
      "--danger": "oklch(0.52 0.19 25)",
      "--danger-surface": "oklch(0.94 0.035 25)",
      "--warning": "oklch(0.44 0.12 75)",
      "--warning-surface": "oklch(0.94 0.040 85)",
      "--focus-ring": "oklch(0.45 0.13 190)",
    });
    expect(dark).toMatchObject({
      "--bg": "oklch(0.16 0.035 275)",
      "--surface-1": "oklch(0.20 0.038 275)",
      "--surface-2": "oklch(0.24 0.036 275)",
      "--text": "oklch(0.94 0.012 275)",
      "--text-muted": "oklch(0.76 0.022 275)",
      "--placeholder": "oklch(0.76 0.022 275)",
      "--line": "oklch(0.34 0.035 275)",
      // L=0.565 is the smallest baseline reduction that clears 4.5:1 after 8-bit sRGB quantization.
      "--primary": "oklch(0.565 0.15 290)",
      "--on-primary": "oklch(0.98 0.010 290)",
      "--presence": "oklch(0.74 0.11 180)",
      "--danger": "oklch(0.68 0.18 25)",
      "--danger-surface": "oklch(0.26 0.060 25)",
      "--warning": "oklch(0.82 0.12 80)",
      "--warning-surface": "oklch(0.26 0.050 80)",
      "--focus-ring": "oklch(0.82 0.13 190)",
    });
  });

  it("separates high-contrast control borders from subtle dividing lines", () => {
    const light = declarations(tokenBlock("light"));
    const dark = declarations(tokenBlock("dark"));

    expect(light["--control-border"]).toBe("oklch(0.66 0.025 275)");
    expect(dark["--control-border"]).toBe("oklch(0.50 0.035 275)");
    expect(
      extractRule(css, [
        '[data-product-shell] input:not([type="radio"]):not([type="checkbox"])',
        "[data-product-shell] textarea",
        "[data-product-shell] select",
      ]),
    ).toMatch(/border:\s*1px solid var\(--control-border\);/);
    expect(
      extractRule(css, [
        ".product-navigation-dialog__header button",
        ".product-mobile-bar__menu",
      ]),
    ).toMatch(/border:\s*1px solid var\(--control-border\);/);
  });

  it("does not read declarations from a later rule", () => {
    const fixture = `.target { color: red; } .later { border: 1px solid var(--control-border); }`;

    expect(extractRule(fixture, [".target"])).not.toMatch(/--control-border/);
  });

  it("uses an opaque semantic placeholder color for product inputs", () => {
    expect(
      extractRule(css, [
        "[data-product-shell] input::placeholder",
        "[data-product-shell] textarea::placeholder",
      ]),
    ).toMatch(/color:\s*var\(--placeholder\);[\s\S]*opacity:\s*1;/);
  });

  it("overrides legacy onboarding, account and memory copy with semantic colors", () => {
    const refresh = css.slice(css.indexOf("/* Task 7 companion experience */"));

    expect(
      extractRule(refresh, [
        ".product-onboarding-page .product-form > label:not(.product-checkbox)",
        ".product-onboarding-page .preference-card strong",
        ".product-onboarding-page .ai-disclosure strong",
      ]),
    ).toMatch(/color:\s*var\(--text\);/);
    expect(
      extractRule(refresh, [
        ".account-form-panel .product-checkbox",
        ".product-onboarding-page .product-checkbox",
      ]),
    ).toMatch(/color:\s*var\(--text\);/);
    expect(
      extractRule(refresh, [
        ".companion-experience .proposal-reason",
        ".companion-experience .proposal-follow-up",
        ".companion-experience .conversation-empty",
      ]),
    ).toMatch(/color:\s*var\(--text-muted\);/);
    expect(
      extractRule(refresh, [".companion-experience .proposal-edit-fields input"]),
    ).toMatch(
      /color:\s*var\(--text\);[\s\S]*background:\s*var\(--surface-1\);[\s\S]*border-color:\s*var\(--control-border\);/,
    );
  });

  it("keeps companion mobile height rules at 720px and below", () => {
    const refresh = css.slice(css.indexOf("/* Task 7 companion experience */"));
    const at760 = refresh.slice(
      refresh.lastIndexOf("@media (max-width: 760px)"),
      refresh.lastIndexOf("@media (max-width: 720px)"),
    );
    const at720 = refresh.slice(refresh.lastIndexOf("@media (max-width: 720px)"));

    expect(at760).toContain(".account-page");
    expect(at760).not.toContain(".companion-experience");
    expect(at720).toContain(".product-shell__main:has(.companion-experience)");
  });
});

describe("Starry Night CSS isolation", () => {
  it("scopes native color schemes and new control rules to the product shell", () => {
    for (const theme of ["light", "dark"] as const) {
      expect(tokenBlock(theme)).not.toMatch(/(?:^|\n)\s*color-scheme\s*:/);
    }

    expect(css).toMatch(
      /html:has\(\[data-product-shell\]\)\s*\{[^}]*color-scheme:\s*light;/,
    );
    expect(css).toMatch(
      /html\[data-theme="dark"\]:has\(\[data-product-shell\]\)\s*\{[^}]*color-scheme:\s*dark;/,
    );

    const foundation = css.split("/* Starry Night product foundation.")[1] ?? "";
    expect(foundation).not.toMatch(/(^|\})\s*(?:button|input|textarea|select)\b/m);
  });

  it("limits reduced-motion overrides to the product shell subtree", () => {
    const reducedMotion = css.match(
      /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]+)\}\s*$/,
    )?.[1];
    expect(reducedMotion).toBeTruthy();
    expect(reducedMotion).not.toMatch(/(^|,)\s*\*(?=,|\s*\{|::)/m);
    expect(reducedMotion).toContain("[data-product-shell] *");
    expect(reducedMotion).toContain("[data-product-shell]::before");
    expect(reducedMotion).toContain("[data-product-shell] *::after");
  });
});
