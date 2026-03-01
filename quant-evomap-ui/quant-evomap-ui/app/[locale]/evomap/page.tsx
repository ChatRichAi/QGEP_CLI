'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import ForceGraph, { type ForceGraphHandle } from '@/components/visualization/ForceGraph';
import GeneCard from '@/components/visualization/GeneCard';
import Legend from '@/components/visualization/Legend';
import {
  fetchEcosystemData,
  type EcosystemNode,
  type EcosystemLink,
  type EcosystemStats,
} from '@/lib/api';

export default function EvoMapPage() {
  const t = useTranslations('evomap');
  const graphRef = useRef<ForceGraphHandle>(null);
  const [nodes, setNodes] = useState<EcosystemNode[]>([]);
  const [links, setLinks] = useState<EcosystemLink[]>([]);
  const [stats, setStats] = useState<EcosystemStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const loadData = async () => {
      try {
        const data = await fetchEcosystemData();
        setNodes(data.nodes);
        setLinks(data.links);
        setStats(data.stats);
        setError(null);
      } catch (e) {
        setError('Failed to load ecosystem data');
        console.error(e);
      } finally {
        setLoading(false);
      }
    };
    loadData();
  }, []);

  const geneNodes = nodes.filter((n) => n.type === 'gene');
  const skillNodes = nodes.filter((n) => n.type === 'skill');
  const agentNodes = nodes.filter((n) => n.type === 'agent');

  const handleResetView = () => {
    sessionStorage.removeItem('evomap_animated');
    window.location.reload();
  };

  const handleRefresh = async () => {
    try {
      const data = await fetchEcosystemData();
      setNodes(data.nodes);
      setLinks(data.links);
      setStats(data.stats);
    } catch {
      // ignore
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center" style={{ height: 'calc(100vh - 70px)' }}>
        <div className="flex items-center gap-3 text-white/40">
          <div className="w-5 h-5 border-2 border-[#667eea]/30 border-t-[#667eea] rounded-full animate-spin" />
          <span>Loading...</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center" style={{ height: 'calc(100vh - 70px)' }}>
        <div className="text-red-400">{error}</div>
      </div>
    );
  }

  return (
    <div className="flex" style={{ height: 'calc(100vh - 70px)' }}>
      <aside className="w-[280px] bg-bg-root border-r border-white/[0.06] p-6 overflow-y-auto flex-shrink-0">
        {/* Gene Templates */}
        <div className="mb-6">
          <h2 className="text-[11px] font-semibold text-white/40 uppercase tracking-wider mb-4">
            {t('geneTemplates')}
          </h2>
          <div className="flex flex-col gap-2.5">
            {geneNodes.map((gene) => (
              <GeneCard
                key={gene.id}
                node={gene}
                onClick={() => graphRef.current?.focusNode(gene.id)}
              />
            ))}
          </div>
        </div>

        {/* Skills */}
        <div className="mb-6">
          <h2 className="text-[11px] font-semibold text-white/40 uppercase tracking-wider mb-4">
            {t('tradingSkills')} ({skillNodes.length})
          </h2>
          <div className="flex flex-col gap-1.5 max-h-[300px] overflow-y-auto">
            {skillNodes.map((skill) => (
              <div
                key={skill.id}
                onClick={() => graphRef.current?.focusNode(skill.id)}
                className="px-3 py-2 rounded-lg cursor-pointer text-white/60 hover:text-white hover:bg-white/[0.05] transition-all"
              >
                <div className="text-[12px] font-medium truncate">
                  {skill.emoji || '📊'} {skill.name}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Agents */}
        {agentNodes.length > 0 && (
          <div className="mb-6">
            <h2 className="text-[11px] font-semibold text-white/40 uppercase tracking-wider mb-4">
              {t('agents')} ({agentNodes.length})
            </h2>
            <div className="flex flex-col gap-2">
              {agentNodes.map((agent) => (
                <div
                  key={agent.id}
                  onClick={() => graphRef.current?.focusNode(agent.id)}
                  className="px-3 py-2 rounded-lg cursor-pointer border border-amber-500/10 bg-amber-500/5 hover:border-amber-500/20 hover:bg-amber-500/10 transition-all"
                >
                  <div className="text-[12px] font-medium text-white/70 truncate">
                    🤖 {agent.name}
                  </div>
                  <div className="text-[10px] text-white/30 mt-1">
                    {agent.summary}
                    {agent.score ? ` · score: ${agent.score}` : ''}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Stats */}
        {stats && (
          <div>
            <h2 className="text-[11px] font-semibold text-white/40 uppercase tracking-wider mb-3">
              {t('stats')}
            </h2>
            <div className="text-[11px] text-white/40 space-y-1.5 font-mono">
              <div>Genes: {stats.total_genes} | Skills: {stats.total_skills}</div>
              <div>Agents: {stats.total_agents} | Links: {stats.total_links}</div>
              <div>Diversity: {stats.shannon_diversity?.toFixed(2)}</div>
            </div>
          </div>
        )}
      </aside>

      <div className="flex-1 relative bg-[radial-gradient(circle_at_50%_50%,#1a1a24_0%,#0a0a0f_100%)]">
        <ForceGraph ref={graphRef} nodes={nodes} links={links} />
        <Legend />

        <div className="absolute bottom-6 right-6 flex gap-3">
          <button
            onClick={handleResetView}
            className="flex items-center gap-2 px-5 py-3 rounded-xl text-[13px] font-semibold transition-all duration-200 bg-white/[0.05] border border-white/[0.08] text-white/80 hover:bg-white/[0.08] hover:border-white/10 hover:-translate-y-0.5"
          >
            🔍 {t('resetView')}
          </button>
          <button
            onClick={handleRefresh}
            className="flex items-center gap-2 px-5 py-3 rounded-xl text-[13px] font-semibold transition-all duration-200 bg-gradient-to-r from-[#667eea] to-[#764ba2] text-white shadow-glow hover:opacity-90 hover:-translate-y-0.5 active:scale-95"
          >
            🔄 {t('refresh')}
          </button>
        </div>
      </div>
    </div>
  );
}
