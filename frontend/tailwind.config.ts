import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // 深靛蓝/青绿主色 — 现代科技感
        brand: {
          50: "#eef4ff",
          100: "#d9e5ff",
          200: "#bcd0ff",
          300: "#8eb0ff",
          400: "#5985ff",
          500: "#3b5fff",
          600: "#2b3df0",
          700: "#232cd4",
          800: "#1f28ab",
          900: "#1e2887",
        },
        // 辅助色：青绿高亮
        accent: {
          50: "#ecfdf7",
          100: "#d0fbe9",
          200: "#a4f5d5",
          300: "#67ebbd",
          400: "#2cd99e",
          500: "#0dbf86",
          600: "#059b6e",
          700: "#087c5b",
          800: "#0b6249",
          900: "#0d513e",
        },
        // 分层中性色
        surface: {
          DEFAULT: "#f7f8fc",       // 页面背景
          card: "#ffffff",          // 卡片背景
          hover: "#f1f3f9",         // 悬停态
          ring: "rgba(59,95,255,0.15)", // 聚焦光环
        },
        ink: {
          DEFAULT: "#1a1d28",
          muted: "#5f6578",
          faint: "#9ca0b0",
        },
        hairline: {
          DEFAULT: "rgba(15,18,30,0.06)",
          strong: "rgba(15,18,30,0.10)",
        },
      },
      fontFamily: {
        sans: [
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "PingFang SC",
          "Hiragino Sans GB",
          "Microsoft YaHei",
          "sans-serif",
        ],
      },
      maxWidth: {
        content: "72rem",
      },
      borderRadius: {
        sm: "6px",
        md: "10px",
        lg: "14px",
        xl: "20px",
        "2xl": "24px",
      },
      boxShadow: {
        // 多层软阴影系统（阴影颜色与底色同色系，不发黑）
        "card-rest": "0 1px 2px rgba(15,18,30,0.04), 0 4px 12px rgba(15,18,30,0.04)",
        "card-hover": "0 2px 4px rgba(15,18,30,0.06), 0 8px 24px rgba(15,18,30,0.08)",
        "card-active": "0 0 0 3px rgba(59,95,255,0.15), 0 2px 4px rgba(15,18,30,0.04)",
        "nav": "0 1px 3px rgba(15,18,30,0.04)",
        "input-focus": "0 0 0 3px rgba(59,95,255,0.12)",
      },
      transitionTimingFunction: {
        "out-expo": "cubic-bezier(0.16, 1, 0.3, 1)",
      },
    },
  },
  plugins: [],
};

export default config;
