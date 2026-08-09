import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#f7f8fa",
        ink: "#101318",
        line: "#dde2e9",
        accent: "#1769ff",
        midnight: "#0b1018",
      },
      boxShadow: { panel: "0 8px 24px rgba(16,19,24,.06)" },
    },
  },
  plugins: [],
};

export default config;
