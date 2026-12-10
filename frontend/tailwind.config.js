/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: { brand: { 50: "#eef4ff", 100: "#dbe7ff", 600: "#1f4fd8", 700: "#1a3fae", 800: "#163485", 900: "#0f2358" } } } },
  plugins: [],
};
