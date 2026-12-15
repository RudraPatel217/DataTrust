import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#060b16",
          900: "#0b1222",
          850: "#0f192e",
          800: "#14213d",
          700: "#1e325c",
        },
      },
    },
  },
  plugins: [],
};

export default config;
