/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"IBM Plex Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        graphite: {
          950: "#0e1114",
          900: "#14181d",
          850: "#191e25",
          800: "#1f262f",
          700: "#2a333e",
        },
        warm: {
          primary: "#f3f1eb",
          secondary: "#9aa4b0",
          muted: "#6b7582",
        },
      },
    },
  },
  plugins: [],
};
