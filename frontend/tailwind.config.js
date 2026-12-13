/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#060A13",
        panel: "#0C1322",
        panelHover: "#131D33",
        borderSubtle: "#1E293B",
        accentCyan: "#06B6D4",
        accentBlue: "#3B82F6",
        accentAmber: "#F59E0B",
        accentRed: "#EF4444",
        accentEmerald: "#10B981",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
