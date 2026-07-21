import type { ReactNode } from "react";

interface ProductShellProps {
  navigation: ReactNode;
  children: ReactNode;
}

export function ProductShell({ navigation, children }: ProductShellProps) {
  return (
    <div className="product-shell" data-product-shell>
      <a className="product-shell__skip-link" href="#product-main">
        跳到主要内容
      </a>
      {navigation}
      <div className="product-shell__viewport">
        <main aria-label="主要内容" className="product-shell__main" id="product-main">
          {children}
        </main>
      </div>
    </div>
  );
}
