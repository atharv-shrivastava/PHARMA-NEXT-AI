import React, { createContext, useContext, useEffect, useState } from "react";

export type ThemeMode = "light" | "dark";

export interface Theme3DTokens {
  stageBgCss: string;
  ambientColor: number;
  ambientIntensity: number;
  rimPrimaryColor: number;
  rimSecondaryColor: number;
  bondColor: number;
  aromaticBondColor: number;
  carbonAtomColor: number;
  navLinkColor: number;
  navLinkOpacity: number;
  flashAlpha: number;
  labelTextColor: string;
}

export const THEME_3D_TOKENS: Record<ThemeMode, Theme3DTokens> = {
  light: {
    stageBgCss: "radial-gradient(circle at 50% 45%, #fcfbf8 0%, #efece4 100%)",
    ambientColor: 0xffffff,
    ambientIntensity: 1.05,
    rimPrimaryColor: 0x0d9488,
    rimSecondaryColor: 0x7c3aed,
    bondColor: 0x334155,
    aromaticBondColor: 0x0284c7,
    carbonAtomColor: 0x475569,
    navLinkColor: 0x64748b,
    navLinkOpacity: 0.38,
    flashAlpha: 0.16,
    labelTextColor: "#1c232d",
  },
  dark: {
    stageBgCss: "radial-gradient(circle at 50% 45%, #101e33 0%, #060d18 82%)",
    ambientColor: 0xdbeafe,
    ambientIntensity: 0.85,
    rimPrimaryColor: 0x22d3ee,
    rimSecondaryColor: 0x8b5cf6,
    bondColor: 0xe2e8f0,
    aromaticBondColor: 0x7dd3fc,
    carbonAtomColor: 0x94a3b8,
    navLinkColor: 0x475569,
    navLinkOpacity: 0.52,
    flashAlpha: 0.28,
    labelTextColor: "#eef2f7",
  },
};

interface ThemeContextValue {
  theme: ThemeMode;
  toggleTheme: () => void;
  setTheme: (t: ThemeMode) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: "light",
  toggleTheme: () => {},
  setTheme: () => {},
});

function getInitialTheme(): ThemeMode {
  try {
    const saved = localStorage.getItem("pharmanex_theme");
    if (saved === "light" || saved === "dark") return saved;
    if (window.matchMedia?.("(prefers-color-scheme: dark)").matches) return "dark";
  } catch {
    // ignore
  }
  return "light";
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setThemeState] = useState<ThemeMode>(getInitialTheme);

  const applyTheme = (next: ThemeMode) => {
    setThemeState(next);
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("pharmanex_theme", next);
    } catch {
      // ignore storage errors
    }
  };

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  return (
    <ThemeContext.Provider
      value={{
        theme,
        toggleTheme: () => applyTheme(theme === "light" ? "dark" : "light"),
        setTheme: applyTheme,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
};

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}
