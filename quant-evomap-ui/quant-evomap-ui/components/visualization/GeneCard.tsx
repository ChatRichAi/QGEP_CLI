'use client';

import { type EcosystemNode } from '@/lib/api';

const GENE_ICONS: Record<string, string> = {
  repair: '🔧',
  optimize: '⚙️',
  innovate: '💡',
};

interface GeneCardProps {
  node: EcosystemNode;
  onClick?: () => void;
}

export default function GeneCard({ node, onClick }: GeneCardProps) {
  const isGene = node.type === 'gene';
  const isSkill = node.type === 'skill';
  const isAgent = node.type === 'agent';

  const borderColor = isGene
    ? node.category === 'repair' ? 'border-red-500/20 bg-red-500/10 hover:border-red-500/30'
    : node.category === 'optimize' ? 'border-amber-500/20 bg-amber-500/10 hover:border-amber-500/30'
    : 'border-emerald-500/20 bg-emerald-500/10 hover:border-emerald-500/30'
    : isAgent
    ? 'border-amber-500/20 bg-amber-500/5 hover:border-amber-500/30'
    : 'border-sky-500/20 bg-sky-500/10 hover:border-sky-500/30';

  const icon = isGene ? (GENE_ICONS[node.category] || '') : isAgent ? '🤖' : (node.emoji || '📊');
  const badge = isGene ? node.category : isAgent ? 'agent' : 'skill';

  return (
    <div
      onClick={onClick}
      className={`rounded-xl p-3.5 cursor-pointer transition-all duration-200 border ${borderColor} hover:translate-x-1`}
    >
      <div className="text-[13px] font-semibold text-white mb-1 truncate">
        {icon} {node.name}
      </div>
      <div className="text-[11px] text-white/40 truncate">
        {node.summary}
      </div>
      <div className="flex items-center gap-2 mt-2">
        <span
          className="text-[10px] px-2 py-0.5 rounded-md font-semibold"
          style={{
            backgroundColor: `${node.color}20`,
            color: node.color,
          }}
        >
          {badge}
        </span>
        {isGene && (
          <span className="text-[10px] text-white/30">
            {(node.signals_match || []).length} signals
          </span>
        )}
        {isSkill && (
          <span className="text-[10px] text-white/30">
            {node.skill_dir || ''}
          </span>
        )}
        {isAgent && node.score != null && (
          <span className="text-[10px] text-white/30">
            score: {node.score}
          </span>
        )}
      </div>
    </div>
  );
}
