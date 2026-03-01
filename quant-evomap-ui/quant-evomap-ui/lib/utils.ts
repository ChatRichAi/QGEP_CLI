// EvoMap category colors
const CATEGORY_COLORS: Record<string, string> = {
  repair: '#ef4444',
  optimize: '#f59e0b',
  innovate: '#10b981',
  skill: '#0ea5e9',
  capsule: '#8b5cf6',
  agent: '#f59e0b',
};

export function getNodeColor(category: string): string {
  return CATEGORY_COLORS[category] || '#6366f1';
}

export function getCategoryBorderColor(category: string): string {
  return CATEGORY_COLORS[category] || 'rgba(255,255,255,0.15)';
}

export function formatNumber(value: number | undefined | null): string {
  if (value === undefined || value === null) return '-';
  return value.toFixed(2);
}

export function formatPercent(value: number | undefined | null): string {
  if (value === undefined || value === null) return '-';
  return `${Math.round(value * 100)}%`;
}

export function truncateId(id: string, length = 8): string {
  if (!id) return '';
  return id.length > length ? `${id.substring(0, length)}...` : id;
}
