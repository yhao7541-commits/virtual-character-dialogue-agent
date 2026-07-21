import { useEffect, useRef, type KeyboardEvent } from "react";

import { ThemeControl } from "./ThemeControl";

export type ProductNavigationItem = "companion" | "memories" | "settings";

const navigationItems: ReadonlyArray<{
  id: ProductNavigationItem;
  label: string;
  icon: "chat" | "memory" | "settings";
}> = [
  { id: "companion", label: "陪伴对话", icon: "chat" },
  { id: "memories", label: "记忆", icon: "memory" },
  { id: "settings", label: "设置", icon: "settings" },
];

interface ProductNavigationProps {
  currentItem: ProductNavigationItem;
  onNavigate: (item: ProductNavigationItem) => void;
}

export function ProductNavigation({ currentItem, onNavigate }: ProductNavigationProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const restoreMenuFocusRef = useRef(true);

  function closeMenu(restoreFocus = true) {
    restoreMenuFocusRef.current = restoreFocus;
    dialogRef.current?.close();
  }

  useEffect(() => {
    if (!window.matchMedia) return;
    const desktop = window.matchMedia("(min-width: 721px)");
    const closeAtDesktop = (event: MediaQueryListEvent) => {
      if (event.matches && dialogRef.current?.open) closeMenu(false);
    };
    desktop.addEventListener("change", closeAtDesktop);
    return () => desktop.removeEventListener("change", closeAtDesktop);
  }, []);

  function navigate(item: ProductNavigationItem, mobile: boolean) {
    onNavigate(item);
    if (mobile) closeMenu();
  }

  function keepDialogFocus(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key !== "Tab") return;
    const dialog = dialogRef.current;
    if (!dialog) return;
    const candidates = [...dialog.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), [href], [tabindex]:not([tabindex="-1"])',
    )];
    const focusable = candidates.filter((element) => {
      if (!(element instanceof HTMLInputElement) || element.type !== "radio") return true;
      const group = candidates.filter(
        (candidate): candidate is HTMLInputElement =>
          candidate instanceof HTMLInputElement &&
          candidate.type === "radio" &&
          candidate.name === element.name,
      );
      return element.checked || (!group.some((radio) => radio.checked) && group[0] === element);
    });
    const first = focusable[0];
    const last = focusable.at(-1);
    if (!first || !last) return;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  return (
    <>
      <aside className="product-navigation" aria-label="产品导航">
        <Brand />
        <NavigationList
          currentItem={currentItem}
          onNavigate={(item) => navigate(item, false)}
        />
        <div className="product-navigation__theme">
          <ThemeControl name="desktop-theme" />
        </div>
      </aside>

      <header className="product-mobile-bar">
        <Brand />
        <button
          aria-label="打开导航菜单"
          className="product-mobile-bar__menu"
          onClick={() => dialogRef.current?.showModal()}
          ref={menuButtonRef}
          type="button"
        >
          <MenuIcon />
        </button>
      </header>

      <dialog
        aria-label="产品导航菜单"
        className="product-navigation-dialog"
        onClose={() => {
          if (restoreMenuFocusRef.current) menuButtonRef.current?.focus();
          restoreMenuFocusRef.current = true;
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape") closeMenu();
          else keepDialogFocus(event);
        }}
        ref={dialogRef}
      >
        <div className="product-navigation-dialog__header">
          <Brand />
          <button aria-label="关闭导航菜单" onClick={() => closeMenu()} type="button">
            <CloseIcon />
          </button>
        </div>
        <NavigationList
          currentItem={currentItem}
          onNavigate={(item) => navigate(item, true)}
        />
        <ThemeControl name="mobile-theme" />
      </dialog>
    </>
  );
}

function NavigationList({
  currentItem,
  onNavigate,
}: {
  currentItem: ProductNavigationItem;
  onNavigate: (item: ProductNavigationItem) => void;
}) {
  return (
    <nav aria-label="主导航">
      {navigationItems.map((item) => (
        <button
          aria-current={currentItem === item.id ? "page" : undefined}
          key={item.id}
          onClick={() => onNavigate(item.id)}
          type="button"
        >
          <NavigationIcon icon={item.icon} />
          <span className="product-navigation__label">{item.label}</span>
        </button>
      ))}
    </nav>
  );
}

function Brand() {
  return (
    <div className="product-navigation__brand" aria-label="星夜低语">
      <span aria-hidden="true" className="product-navigation__brand-mark">
        星
      </span>
      <span className="product-navigation__brand-copy">
        <strong>星夜低语</strong>
        <small>安静陪你聊一会儿</small>
      </span>
    </div>
  );
}

function NavigationIcon({ icon }: { icon: "chat" | "memory" | "settings" }) {
  const paths = {
    chat: <path d="M5 5.5h14v10H9l-4 3v-13Z" />,
    memory: <path d="M7 4h9a2 2 0 0 1 2 2v14H8a2 2 0 0 1-2-2V5a1 1 0 0 1 1-1Zm2 4h6M9 12h6" />,
    settings: <path d="M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Zm0-5v2m0 13v2m8.5-8.5h-2m-13 0h-2m14.51-6.01-1.42 1.42M7.4 16.6l-1.42 1.42m12.03 0-1.42-1.42M7.4 7.4 5.98 5.98" />,
  };
  return (
    <svg aria-hidden="true" fill="none" viewBox="0 0 24 24">
      <g stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8">
        {paths[icon]}
      </g>
    </svg>
  );
}

function MenuIcon() {
  return (
    <svg aria-hidden="true" fill="none" viewBox="0 0 24 24">
      <path d="M5 7h14M5 12h14M5 17h14" stroke="currentColor" strokeLinecap="round" strokeWidth="2" />
    </svg>
  );
}

function CloseIcon() {
  return (
    <svg aria-hidden="true" fill="none" viewBox="0 0 24 24">
      <path d="m7 7 10 10M17 7 7 17" stroke="currentColor" strokeLinecap="round" strokeWidth="2" />
    </svg>
  );
}
