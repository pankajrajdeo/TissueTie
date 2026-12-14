const token = (name) => `hsl(var(--${name}) / <alpha-value>)`;

export default {
  darkMode: ['class', '[data-theme="dark"]'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        background: token('background'),
        surface: token('surface'),
        sunken: token('sunken'),
        foreground: token('foreground'),
        muted: token('muted'),
        subtle: token('subtle'),
        border: token('border'),
        strong: token('border-strong'),
        accent: token('accent'),
        'accent-fg': token('accent-foreground'),
        'accent-soft': token('accent-soft'),
        danger: token('danger'),
        'tier-cell': token('tier-cell'),
        'tier-spot': token('tier-spot'),
        'tier-region': token('tier-region'),
        'tier-pending': token('tier-pending'),
      },
      borderRadius: { DEFAULT: 'var(--radius-control)', sm: '2px', md: 'var(--radius-control)', lg: 'var(--radius-panel)' },
      fontFamily: { sans: 'var(--font-sans)', mono: 'var(--font-mono)' },
      boxShadow: { float: 'var(--shadow-float)' }
    }
  },
  plugins: []
};
