import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#060914", 900: "#0a1020", 850: "#0d1428", 800: "#111a33", 700: "#1a2647", 600: "#253459" },
      },
      fontFamily: { sans: ["var(--font-sans)", "ui-sans-serif", "system-ui"], mono: ["var(--font-mono)", "ui-monospace"] },
      boxShadow: { glow: "0 0 0 1px rgba(99,102,241,.25), 0 8px 30px -10px rgba(99,102,241,.35)" },
    },
  },
  plugins: [],
} satisfies Config;
