export const tokens = {
  bg: {
    app: '#0b0d12',
    panel: '#12151d',
    tile: '#171a23',
    hover: '#1e222d',
    selected: '#2a3042',
  },
  border: {
    subtle: '#232836',
    strong: '#2f3547',
  },
  text: {
    primary: '#e6e8ef',
    secondary: '#9099aa',
    muted: '#5c6374',
    accent: '#7aa9ff',
    success: '#57c389',
    warn: '#e0b050',
    error: '#e06b6b',
  },
  domain: {
    economy: '#7aa9ff',
    military: '#e06b6b',
    climate: '#57c389',
    energy: '#e0b050',
    demographics: '#b98be0',
    geopolitics: '#64c4d5',
    finance: '#f09868',
    social: '#d09be0',
    technology: '#8ed3b3',
    media: '#c7a7e0',
    regulatory: '#a0b0c0',
    corporate: '#cfb883',
  },
  font: {
    sans: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
    mono: '"JetBrains Mono", "SF Mono", Menlo, Consolas, monospace',
  },
};

export type Tokens = typeof tokens;
