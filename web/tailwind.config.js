export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#04070b", 900: "#0a111a", 800: "#0f1b28", 700: "#173044", 600: "#1f4660" },
        hud: {
          DEFAULT: "#22d3ee",
          glow: "#8be9f9",
          dim: "#0e7490",
          ok: "#34d399",
          warn: "#fbbf24",
          crit: "#ff3b5c",
        },
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Cascadia Code", "Consolas", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
