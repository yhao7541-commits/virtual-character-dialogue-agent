import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { ProductShell } from "./ProductShell";

afterEach(cleanup);

it("keeps navigation outside one labelled main content region", () => {
  render(
    <ProductShell navigation={<nav aria-label="测试导航">导航</nav>}>
      <h1>今晚想说些什么？</h1>
    </ProductShell>,
  );

  const main = screen.getByRole("main", { name: "主要内容" });
  expect(withinMain(main, screen.getByRole("heading", { level: 1 }))).toBe(true);
  expect(main).not.toContainElement(screen.getByRole("navigation", { name: "测试导航" }));
  expect(screen.getByRole("link", { name: "跳到主要内容" })).toHaveAttribute(
    "href",
    "#product-main",
  );
});

function withinMain(main: HTMLElement, element: HTMLElement) {
  return main.contains(element);
}
