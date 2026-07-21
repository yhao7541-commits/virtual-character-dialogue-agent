import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");

type Color = [number, number, number];

function themeTokens(theme: "light" | "dark") {
  const selector =
    theme === "light"
      ? /:root,\s*:root\[data-theme="light"\]\s*\{([^}]+)\}/
      : /:root\[data-theme="dark"\]\s*\{([^}]+)\}/;
  const block = css.match(selector)?.[1];
  expect(block, `${theme} theme token block`).toBeTruthy();

  return Object.fromEntries(
    [...(block ?? "").matchAll(/(--[\w-]+):\s*(oklch\([^)]+\))/g)].map(
      ([, name, value]) => [name, value],
    ),
  );
}

function oklchToSrgb(value: string): Color {
  const match = value.match(
    /oklch\(\s*([\d.]+)(?:%?)\s+([\d.]+)\s+([\d.]+)(?:deg)?\s*\)/,
  );
  if (!match) throw new Error(`Invalid OKLCH token: ${value}`);
  const rawLightness = Number(match[1]);
  const lightness = rawLightness > 1 ? rawLightness / 100 : rawLightness;
  const chroma = Number(match[2]);
  const hue = (Number(match[3]) * Math.PI) / 180;
  const a = chroma * Math.cos(hue);
  const b = chroma * Math.sin(hue);

  const lPrime = lightness + 0.3963377774 * a + 0.2158037573 * b;
  const mPrime = lightness - 0.1055613458 * a - 0.0638541728 * b;
  const sPrime = lightness - 0.0894841775 * a - 1.291485548 * b;
  const l = lPrime ** 3;
  const m = mPrime ** 3;
  const s = sPrime ** 3;

  const linear: Color = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
  return linear.map((channel) =>
    channel <= 0.0031308
      ? Math.max(0, 12.92 * channel)
      : Math.min(1, 1.055 * channel ** (1 / 2.4) - 0.055),
  ) as Color;
}

function luminance(value: string) {
  return oklchToSrgb(value)
    .map((channel) => Math.round(channel * 255) / 255)
    .map((channel) =>
      channel <= 0.04045
        ? channel / 12.92
        : ((channel + 0.055) / 1.055) ** 2.4,
    )
    .reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0);
}

function contrast(first: string, second: string) {
  const [lighter, darker] = [luminance(first), luminance(second)].sort((a, b) => b - a);
  return (lighter + 0.05) / (darker + 0.05);
}

describe.each(["light", "dark"] as const)("%s theme contrast", (theme) => {
  const tokens = themeTokens(theme);
  const textPairs = [
    ["--text", "--bg"],
    ["--text", "--surface-1"],
    ["--text-muted", "--surface-1"],
    ["--placeholder", "--surface-1"],
    ["--on-primary", "--primary"],
    ["--danger", "--danger-surface"],
    ["--warning", "--warning-surface"],
  ] as const;

  it.each(textPairs)("keeps %s readable on %s", (foreground, background) => {
    expect(contrast(tokens[foreground], tokens[background])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["--bg", "--surface-1"] as const)(
    "keeps the focus ring visible against %s",
    (background) => {
      expect(contrast(tokens["--focus-ring"], tokens[background])).toBeGreaterThanOrEqual(3);
    },
  );

  it("keeps control boundaries visible against the primary surface", () => {
    expect(contrast(tokens["--control-border"], tokens["--surface-1"])).toBeGreaterThanOrEqual(
      3,
    );
  });

  it("keeps the rendered companion name on the theme text token", () => {
    const heading = css.match(/\.companion-name-heading h1\s*\{([^}]+)\}/)?.[1];
    expect(heading).toContain("color: var(--text)");
    expect(contrast(tokens["--text"], tokens["--surface-1"])).toBeGreaterThanOrEqual(4.5);
  });
});
