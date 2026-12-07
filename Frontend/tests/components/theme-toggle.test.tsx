import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import {
  THEME_INIT_SCRIPT,
  THEME_STORAGE_KEY,
  ThemeProvider,
  useTheme,
} from "@/components/layout/theme-provider";
import { ThemeToggle } from "@/components/layout/theme-toggle";

function ThemeProbe() {
  const { theme, resolvedTheme, setTheme } = useTheme();
  return (
    <div>
      <span data-testid="theme-state">{`${theme}:${resolvedTheme}`}</span>
      <button type="button" onClick={() => setTheme("dark")}>
        Enable Dark
      </button>
      <button type="button" onClick={() => setTheme("light")}>
        Enable Light
      </button>
      <button type="button" onClick={() => setTheme("system")}>
        Use System
      </button>
    </div>
  );
}

describe("Dark theme (AC-31.1)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
    document.documentElement.style.colorScheme = "";
  });

  it("persists theme choice to localStorage and toggles dark class on root element", () => {
    render(
      <ThemeProvider>
        <ThemeToggle />
        <ThemeProbe />
      </ThemeProvider>
    );

    expect(screen.getByRole("button", { name: "Color theme" })).toBeInTheDocument();
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Enable Dark" }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(screen.getByTestId("theme-state")).toHaveTextContent("dark:dark");

    fireEvent.click(screen.getByRole("button", { name: "Enable Light" }));
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.colorScheme).toBe("light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(screen.getByTestId("theme-state")).toHaveTextContent("light:light");

    // Pre-hydration init script restores persisted dark mode immediately.
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
    expect(() => new Function(THEME_INIT_SCRIPT)()).not.toThrow();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });
});
