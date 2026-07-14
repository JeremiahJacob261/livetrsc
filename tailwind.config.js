/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F7F7F4',
        ink: '#111827',
        emerald: {
          50: '#EFFAF5',
          100: '#D9F2E6',
          600: '#0F8A5F',
          700: '#0B704D',
          800: '#085A3E',
        },
      },
      boxShadow: {
        soft: '0 8px 24px rgba(17, 24, 39, 0.06)',
      },
      fontFamily: {
        sans: ['Inter', 'Geist', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
