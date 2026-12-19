/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ocean: {
          DEFAULT: '#0B5F9E',
          hover: '#084B7D',
          deep: '#062D4A',
          light: '#167CB6',
        },
        bluebg: '#F3F8FC',
        bluebadge: '#DDEFFA',
        blueaccent: '#85C6E8',
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        soft: '0 8px 30px -12px rgba(11, 95, 158, 0.12)',
        card: '0 2px 12px -4px rgba(23, 42, 58, 0.08)',
      },
    },
  },
  plugins: [],
};
