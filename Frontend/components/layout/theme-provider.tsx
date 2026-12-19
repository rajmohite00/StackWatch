"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Toaster } from "sonner";

export type ThemeMode = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "stackwatch-theme";

export const THEME_INIT_SCRIPT = `(function(){try{var k='${THEME_STORAGE_KEY}';var v=window.localStorage.getItem(k);var m=v==='light'||v==='dark'?v:'system';var d=m==='dark'||(m==='system'&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);var r=document.documentElement;if(d){r.classList.add('dark');r.style.colorScheme='dark';}else{r.classList.remove('dark');r.style.colorScheme='light';}}catch(e){}})();`;

type ThemeContextValue = {
  theme: ThemeMode;
  resolvedTheme: ResolvedTheme;
  setTheme: (next: ThemeMode) => void;
};

const ThemeContext = createContext<ThemeContextValue | null>(null);

function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return "light";
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readStoredTheme(): ThemeMode {
  if (typeof window === "undefined") {
    return "system";
  }
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") {
      return raw;
    }
  } catch {
    // Ignore storage read errors in restricted contexts.
  }
  return "system";
}

function applyDocumentTheme(resolved: ResolvedTheme): void {
  if (typeof document === "undefined") {
    return;
  }
  const root = document.documentElement;
  root.classList.toggle("dark", resolved === "dark");
  root.style.colorScheme = resolved;
}

type ViewTransitionDocument = Document & {
  startViewTransition?: (update: () => void) => { finished: Promise<void> };
};

let fallbackTimer: ReturnType<typeof setTimeout> | null = null;

/**
 * Switch themes smoothly. Where the browser supports view transitions the
 * whole page crossfades as one layer; elsewhere a short colour transition is
 * switched on just for the duration of the change.
 */
function transitionDocumentTheme(resolved: ResolvedTheme): void {
  if (typeof document === "undefined" || typeof window === "undefined") {
    return;
  }
  const root = document.documentElement;
  if (root.classList.contains("dark") === (resolved === "dark")) {
    applyDocumentTheme(resolved);
    return;
  }

  const reduceMotion =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion) {
    applyDocumentTheme(resolved);
    return;
  }

  const doc = document as ViewTransitionDocument;
  if (typeof doc.startViewTransition === "function") {
    try {
      doc.startViewTransition(() => applyDocumentTheme(resolved));
      return;
    } catch {
      // Fall through to the class-based transition.
    }
  }

  root.classList.add("sw-theme-fallback");
  applyDocumentTheme(resolved);
  if (fallbackTimer) clearTimeout(fallbackTimer);
  fallbackTimer = setTimeout(() => {
    root.classList.remove("sw-theme-fallback");
    fallbackTimer = null;
  }, 320);
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>("system");
  const [systemTheme, setSystemTheme] = useState<ResolvedTheme>("light");

  useEffect(() => {
    const initial = readStoredTheme();
    const sys = getSystemTheme();
    setThemeState(initial);
    setSystemTheme(sys);
    applyDocumentTheme(initial === "system" ? sys : initial);

    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handleChange = () => {
      const nextSys: ResolvedTheme = mq.matches ? "dark" : "light";
      setSystemTheme(nextSys);
      const current = readStoredTheme();
      if (current === "system") {
        transitionDocumentTheme(nextSys);
      }
    };
    mq.addEventListener("change", handleChange);
    return () => mq.removeEventListener("change", handleChange);
  }, []);

  const resolvedTheme: ResolvedTheme = theme === "system" ? systemTheme : theme;

  const setTheme = useCallback(
    (next: ThemeMode) => {
      setThemeState(next);
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Ignore storage write errors in restricted contexts.
      }
      const nextResolved: ResolvedTheme = next === "system" ? getSystemTheme() : next;
      setSystemTheme(getSystemTheme());
      transitionDocumentTheme(nextResolved);
    },
    []
  );

  return (
    <ThemeContext.Provider value={{ theme, resolvedTheme, setTheme }}>
      {children}
      <Toaster
        position="bottom-right"
        theme={resolvedTheme}
        gap={8}
        toastOptions={{
          style: {
            background: "var(--surface)",
            color: "var(--text)",
            border: "1px solid var(--border-strong)",
            borderRadius: "10px",
            boxShadow: "var(--shadow-elevated)",
            fontFamily: "var(--font-sans)",
          },
        }}
      />
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return {
      theme: "system",
      resolvedTheme: "light",
      setTheme: () => undefined,
    };
  }
  return ctx;
}
