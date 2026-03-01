'use client';

import { useTranslations } from 'next-intl';

const legendItems = [
  { color: '#ef4444', key: 'geneRepair', shape: 'circle' },
  { color: '#f59e0b', key: 'geneOptimize', shape: 'circle' },
  { color: '#10b981', key: 'geneInnovate', shape: 'circle' },
  { color: '#0ea5e9', key: 'skill', shape: 'rect' },
  { color: '#f59e0b', key: 'agent', shape: 'ring' },
  { color: '#8b5cf6', key: 'capsule', shape: 'circle' },
];

export default function Legend() {
  const t = useTranslations('legend');

  return (
    <div className="absolute bottom-6 left-6 glass rounded-xl p-4 border border-white/[0.08]">
      <div className="text-[10px] font-semibold text-white/40 uppercase tracking-wider mb-3">
        {t('title')}
      </div>
      {legendItems.map((item) => (
        <div key={item.key} className="flex items-center gap-2.5 my-2 text-xs text-white/70">
          <div
            className={
              item.shape === 'rect' ? 'w-4 h-2.5 rounded-sm'
              : item.shape === 'ring' ? 'w-3 h-3 rounded-full'
              : 'w-3 h-3 rounded-full'
            }
            style={{
              backgroundColor: item.shape === 'ring' ? 'transparent' : item.color,
              border: item.shape === 'ring' ? `2px solid ${item.color}` : 'none',
              boxShadow: `0 0 6px ${item.color}60`,
            }}
          />
          <span>{t(item.key as any)}</span>
        </div>
      ))}
    </div>
  );
}
