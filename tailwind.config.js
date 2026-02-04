/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./*.html",
    "./mockups/**/*.html",
    "./samples/**/*.html"
  ],
  theme: {
    extend: {
      colors: {
        primary: '#137fec',
        schedule: '#0ea5e9',
        'schedule-dark': '#0284c7',
        xai: '#1e293b',
        'xai-dark': '#0f172a',
        sheets: '#059669',
        'sheets-dark': '#047857',
      },
    },
  },
  plugins: [],
}
