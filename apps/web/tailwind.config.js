/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        background: '#09090b',
        surface: '#111114',
        border: '#27272a',
        accent: '#3b82f6',
      },
    },
  },
  plugins: [],
}
