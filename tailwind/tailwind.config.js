module.exports = {
  content: ["../scripts/generate_site.py"],
  // v5부터 화면 스타일은 input.css의 일반 CSS 규칙으로 작성한다(Tailwind 유틸리티 미사용).
  // 그래서 v4에서 JS가 조합하던 클래스용 safelist는 더 이상 필요 없다.
  safelist: [],
  theme: {
    extend: {
      colors: {
        primary: "#00288e",
        secondary: "#006591",
        "accent-blue": "#3b82f6",
        surface: "#f7f9fb",
        "surface-container-low": "#f2f4f6",
        "surface-container-lowest": "#ffffff",
        "outline-variant": "#c4c5d5",
        "on-surface": "#191c1e",
        "on-surface-variant": "#444653",
      },
      borderRadius: { DEFAULT: "0.125rem", lg: "0.25rem", xl: "0.5rem", full: "0.75rem" },
      fontSize: {
        "headline-md": ["20px", { lineHeight: "28px", fontWeight: "600" }],
        "label-md": ["12px", { lineHeight: "16px", letterSpacing: "0.05em", fontWeight: "600" }],
        "body-lg": ["16px", { lineHeight: "24px", fontWeight: "400" }],
        "body-sm": ["14px", { lineHeight: "20px", fontWeight: "400" }],
      },
    },
  },
  plugins: [],
};
