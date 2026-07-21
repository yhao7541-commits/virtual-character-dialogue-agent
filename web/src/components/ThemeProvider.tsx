import { useEffect, type ReactNode } from "react";

import {
  startThemeRuntime,
  stopThemeRuntime,
  useThemeState,
} from "../stores/themeStore";

export function ThemeProvider({ children }: { children: ReactNode }) {
  useThemeState();

  useEffect(() => {
    startThemeRuntime();
    return stopThemeRuntime;
  }, []);

  return children;
}
