"use client";

import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTheme, type ThemeMode } from "@/components/layout/theme-provider";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const OPTIONS: { value: ThemeMode; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

export function ThemeToggle() {
  const { theme, resolvedTheme, setTheme } = useTheme();
  const isDark = resolvedTheme === "dark";

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Color theme"
          className="relative h-8 w-8 overflow-hidden text-muted"
        >
          <Sun
            aria-hidden="true"
            strokeWidth={1.5}
            className={`absolute h-4 w-4 transition-[transform,opacity] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
              isDark ? "translate-y-3 rotate-45 opacity-0" : "translate-y-0 rotate-0 opacity-100"
            }`}
          />
          <Moon
            aria-hidden="true"
            strokeWidth={1.5}
            className={`absolute h-4 w-4 transition-[transform,opacity] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
              isDark ? "translate-y-0 rotate-0 opacity-100" : "-translate-y-3 -rotate-45 opacity-0"
            }`}
          />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-40 min-w-0">
        {OPTIONS.map((opt) => {
          const Icon = opt.icon;
          const selected = theme === opt.value;
          return (
            <DropdownMenuItem
              key={opt.value}
              onSelect={() => setTheme(opt.value)}
              aria-checked={selected}
              className="justify-between gap-4"
            >
              <span className="flex items-center gap-2">
                <Icon />
                <span>{opt.label}</span>
              </span>
              {selected && <Check className="!text-text" />}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
