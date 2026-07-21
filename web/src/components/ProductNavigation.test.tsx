import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";

import { ProductNavigation } from "./ProductNavigation";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("uses one accessible model for desktop, rail, and mobile navigation", () => {
  render(<ProductNavigation currentItem="companion" onNavigate={vi.fn()} />);

  const navigations = screen.getAllByRole("navigation", { hidden: true });
  expect(navigations).toHaveLength(2);
  for (const navigation of navigations) {
    expect(within(navigation).getByRole("button", { name: "陪伴对话", hidden: true })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(navigation).getByRole("button", { name: "记忆", hidden: true })).not.toHaveAttribute(
      "aria-current",
    );
    expect(within(navigation).getByRole("button", { name: "设置", hidden: true })).not.toHaveAttribute(
      "aria-current",
    );
  }
});

it("opens the mobile dialog and returns focus after close or Escape", async () => {
  const user = userEvent.setup();
  render(<ProductNavigation currentItem="companion" onNavigate={vi.fn()} />);
  const trigger = screen.getByRole("button", { name: "打开导航菜单" });
  const dialog = screen.getByRole("dialog", { hidden: true });

  await user.click(trigger);
  expect(dialog).toHaveAttribute("open");
  await user.click(within(dialog).getByRole("button", { name: "关闭导航菜单" }));
  expect(dialog).not.toHaveAttribute("open");
  expect(trigger).toHaveFocus();

  await user.click(trigger);
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(dialog).not.toHaveAttribute("open");
  expect(trigger).toHaveFocus();
});

it("keeps Tab focus inside the open mobile dialog", async () => {
  const user = userEvent.setup();
  render(<ProductNavigation currentItem="companion" onNavigate={vi.fn()} />);
  const trigger = screen.getByRole("button", { name: "打开导航菜单" });
  const dialog = screen.getByRole("dialog", { hidden: true });

  await user.click(trigger);
  const first = within(dialog).getByRole("button", { name: "关闭导航菜单" });
  const last = within(dialog).getAllByRole("radio").find((radio) =>
    (radio as HTMLInputElement).checked
  );
  expect(last).toBeDefined();

  last!.focus();
  fireEvent.keyDown(dialog, { key: "Tab" });
  expect(first).toHaveFocus();

  first.focus();
  fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
  expect(last).toHaveFocus();
});

it("offers all three theme preferences in desktop and mobile contexts", () => {
  render(<ProductNavigation currentItem="companion" onNavigate={vi.fn()} />);

  expect(screen.getAllByRole("radio", { name: "跟随系统", hidden: true })).toHaveLength(2);
  expect(screen.getAllByRole("radio", { name: "浅色", hidden: true })).toHaveLength(2);
  expect(screen.getAllByRole("radio", { name: "深色", hidden: true })).toHaveLength(2);
});

it("closes an open mobile dialog when the layout crosses into desktop", async () => {
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      media: "(min-width: 721px)",
      onchange: null,
      addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) =>
        listeners.add(listener),
      removeEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) =>
        listeners.delete(listener),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  const user = userEvent.setup();
  const view = render(<ProductNavigation currentItem="companion" onNavigate={vi.fn()} />);
  const trigger = screen.getByRole("button", { name: "打开导航菜单" });
  const dialog = screen.getByRole("dialog", { hidden: true });
  await user.click(trigger);

  act(() => {
    listeners.forEach((listener) =>
      listener({ matches: true, media: "(min-width: 721px)" } as MediaQueryListEvent),
    );
  });

  expect(dialog).not.toHaveAttribute("open");
  view.unmount();
  expect(listeners).toHaveLength(0);
});
