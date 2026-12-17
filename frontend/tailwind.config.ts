import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F6F4F0',
        mute: '#6B726E',
        tint: '#E8EFEA',
        chip: '#EFECE6',
        sand: '#E9E5DD',
        rule: '#EFECE6',
        ink: '#1F2421',
        brand: { DEFAULT: '#1F4D3A', dark: '#163829' },
        line: '#E5E1DA',
        soft: '#4A514D',
        amber: { deep: '#B26A00' },
      },
      fontFamily: {
        display: ['"Bricolage Grotesque Variable"', '"Bricolage Grotesque"', '"Helvetica Neue"', 'Arial', 'sans-serif'],
        sans: ['"Inter Variable"', 'Inter', '-apple-system', 'BlinkMacSystemFont', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'Menlo', 'monospace'],
      },
      borderRadius: { card: '22px', box: '16px' },
      boxShadow: {
        card: '0 1px 2px rgba(31,36,33,.05), 0 8px 22px -14px rgba(31,36,33,.22)',
        float: '0 1px 2px rgba(31,36,33,.08), 0 22px 44px -18px rgba(31,36,33,.5)',
        pill: '0 1px 2px rgba(0,0,0,.12)',
      },
    },
  },
  plugins: [],
} satisfies Config
