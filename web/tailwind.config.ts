import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["MiSans", "HarmonyOS Sans SC", "Segoe UI", "sans-serif"],
        mono: ["IBM Plex Mono", "Cascadia Code", "monospace"],
      },
      colors: {
        graphite: {
          950: "#0a0a0d",
          900: "#111217",
          850: "#151821",
          800: "#1a1f2c",
        },
        accent: {
          500: "#ff8a30",
          400: "#ffb055",
          300: "#ffd7a3",
        },
      },
      boxShadow: {
        panel: "0 20px 60px rgba(0, 0, 0, 0.45)",
      },
      backgroundImage: {
        "studio-grid":
          "radial-gradient(circle at 1px 1px, rgba(255,255,255,0.08) 1px, transparent 0)",
      },
    },
  },
  plugins: [],
} satisfies Config;

