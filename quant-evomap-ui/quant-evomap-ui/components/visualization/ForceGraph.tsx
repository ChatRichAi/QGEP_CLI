'use client';

import { useEffect, useRef, useState, forwardRef, useImperativeHandle } from 'react';
import { useTranslations } from 'next-intl';
import * as d3 from 'd3';
import { type EcosystemNode, type EcosystemLink } from '@/lib/api';
import { getNodeColor, getCategoryBorderColor } from '@/lib/utils';

const GENE_ICONS: Record<string, string> = {
  repair: '🔧',
  optimize: '⚙️',
  innovate: '💡',
};

interface ForceGraphProps {
  nodes: EcosystemNode[];
  links: EcosystemLink[];
  onNodeClick?: (node: EcosystemNode) => void;
}

export interface ForceGraphHandle {
  focusNode: (nodeId: string) => void;
}

const ForceGraph = forwardRef<ForceGraphHandle, ForceGraphProps>(function ForceGraph({ nodes, links, onNodeClick }, ref) {
  const t = useTranslations('tooltip');
  const svgRef = useRef<SVGSVGElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const zoomRef = useRef<d3.ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const simNodesRef = useRef<EcosystemNode[]>([]);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });

  useImperativeHandle(ref, () => ({
    focusNode(nodeId: string) {
      const svgEl = svgRef.current;
      const zoomBehavior = zoomRef.current;
      if (!svgEl || !zoomBehavior) return;

      const target = simNodesRef.current.find((n) => n.id === nodeId) as any;
      if (!target || target.x == null || target.y == null) return;

      const { width, height } = dimensions;
      const scale = 2;
      const transform = d3.zoomIdentity
        .translate(width / 2 - target.x * scale, height / 2 - target.y * scale)
        .scale(scale);

      d3.select(svgEl)
        .transition()
        .duration(750)
        .call(zoomBehavior.transform, transform);
    },
  }), [dimensions]);

  useEffect(() => {
    const updateDimensions = () => {
      if (containerRef.current) {
        setDimensions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight,
        });
      }
    };
    updateDimensions();
    window.addEventListener('resize', updateDimensions);
    return () => window.removeEventListener('resize', updateDimensions);
  }, []);

  useEffect(() => {
    if (!svgRef.current || !nodes.length || !dimensions.width) return;

    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();

    const { width, height } = dimensions;
    const g = svg.append('g');

    const zoom = d3.zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform.toString());
      });

    svg.call(zoom);
    zoomRef.current = zoom;
    simNodesRef.current = nodes;

    const nodeMap = new Map(nodes.map((n) => [n.id, n]));
    const validLinks = links.filter(
      (l) => nodeMap.has(l.source as string) && nodeMap.has(l.target as string)
    );

    const simulation = d3
      .forceSimulation(nodes as d3.SimulationNodeDatum[])
      .force(
        'link',
        d3.forceLink(validLinks)
          .id((d: any) => d.id)
          .distance((d: any) => d.type === 'applies_to' ? 90 : 160)
          .strength(0.4)
      )
      .force('charge', d3.forceManyBody().strength((d: any) =>
        d.type === 'gene' ? -500 : d.type === 'agent' ? -300 : -100
      ))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius((d: any) => (d.radius || 12) + 8));

    const shouldAnimate = !sessionStorage.getItem('evomap_animated');

    // Links
    const link = g
      .append('g')
      .selectAll('line')
      .data(validLinks)
      .join('line')
      .attr('class', 'link')
      .attr('stroke', (d) =>
        d.type === 'applies_to' ? '#0ea5e9'
        : d.type === 'operates' || d.type === 'monitors' ? '#f59e0b'
        : '#64748b'
      )
      .attr('stroke-width', (d) =>
        d.type === 'applies_to' ? 0.8
        : d.type === 'operates' ? 1.2
        : d.type === 'monitors' ? 0.6
        : Math.min(1 + (d.shared_count || 0) * 0.5, 4)
      )
      .attr('stroke-opacity', (d) =>
        d.type === 'applies_to' ? 0.25
        : d.type === 'operates' ? 0.5
        : d.type === 'monitors' ? 0.2
        : 0.4
      )
      .attr('stroke-dasharray', (d) =>
        d.type === 'applies_to' ? '4,3'
        : d.type === 'monitors' ? '2,4'
        : null
      );

    // Nodes
    const node = g
      .append('g')
      .selectAll<SVGGElement, EcosystemNode>('g')
      .data(nodes)
      .join('g')
      .attr('class', 'node')
      .call(
        d3.drag<SVGGElement, EcosystemNode>()
          .on('start', (event, d: any) => {
            if (!event.active) simulation.alphaTarget(0.3).restart();
            d.fx = d.x;
            d.fy = d.y;
          })
          .on('drag', (event, d: any) => {
            d.fx = event.x;
            d.fy = event.y;
          })
          .on('end', (event, d: any) => {
            if (!event.active) simulation.alphaTarget(0);
            d.fx = null;
            d.fy = null;
          })
      );

    // Render node shapes per type
    node.each(function (d) {
      const el = d3.select(this);
      if (d.type === 'skill') {
        // Skill → rounded rectangle
        el.append('rect')
          .attr('x', -18).attr('y', -9)
          .attr('width', 36).attr('height', 18)
          .attr('rx', 5)
          .attr('fill', d.color || '#0ea5e9')
          .attr('stroke', 'rgba(255,255,255,0.12)')
          .attr('stroke-width', 1);
        el.append('text')
          .text(d.emoji || '📊')
          .attr('text-anchor', 'middle').attr('y', 5)
          .attr('font-size', '10px');
      } else if (d.type === 'agent') {
        // Agent → hexagon-style circle with double ring
        const r = d.radius || 14;
        el.append('circle')
          .attr('r', r + 3)
          .attr('fill', 'none')
          .attr('stroke', '#f59e0b')
          .attr('stroke-width', 1.5)
          .attr('stroke-opacity', 0.4)
          .attr('stroke-dasharray', '3,2');
        el.append('circle')
          .attr('r', r)
          .attr('fill', d.color || '#f59e0b')
          .attr('fill-opacity', 0.15)
          .attr('stroke', '#f59e0b')
          .attr('stroke-width', 2)
          .style('filter', 'drop-shadow(0 0 8px rgba(245, 158, 11, 0.4))');
        el.append('text')
          .text('🤖')
          .attr('text-anchor', 'middle').attr('y', 5)
          .attr('font-size', '12px');
      } else {
        // Gene / Capsule → circle
        const r = d.radius || 14;
        el.append('circle')
          .attr('r', r)
          .attr('fill', d.color || getNodeColor(d.category))
          .attr('stroke', getCategoryBorderColor(d.category))
          .attr('stroke-width', 2)
          .style('filter', d.category === 'innovate'
            ? 'drop-shadow(0 0 10px rgba(16, 185, 129, 0.5))'
            : 'drop-shadow(0 0 6px rgba(102, 126, 234, 0.3))');
        el.append('text')
          .text(GENE_ICONS[d.category] || (d.type === 'capsule' ? '💊' : ''))
          .attr('text-anchor', 'middle').attr('y', 5)
          .attr('font-size', d.type === 'gene' ? '14px' : '10px');
      }
    });

    // Labels for Gene and Agent nodes
    node.filter((d) => d.type === 'gene' || d.type === 'agent')
      .append('text')
      .text((d) => d.name)
      .attr('x', 0)
      .attr('y', (d) => (d.radius || 18) + 18)
      .attr('text-anchor', 'middle')
      .attr('font-size', '11px')
      .attr('fill', (d) => d.type === 'agent' ? 'rgba(245, 158, 11, 0.7)' : 'rgba(255, 255, 255, 0.7)')
      .attr('font-weight', '500');

    // Tooltip
    node.on('mouseover', function (event, d) {
      if (!tooltipRef.current) return;
      let html = '';
      if (d.type === 'gene') {
        const signals = (d.signals_match || []).join(', ') || '—';
        html = `
          <div class="font-semibold text-white mb-2 pb-2 border-b border-white/10">
            ${GENE_ICONS[d.category] || ''} ${d.name}
          </div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>${t('type')}:</span>
            <span class="font-medium" style="color: ${d.color}">Gene · ${d.category}</span>
          </div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>Signals:</span>
            <span class="text-white/80 font-medium text-[11px]">${signals}</span>
          </div>
          <div class="mt-2 text-[11px] text-white/50">${d.summary}</div>`;
      } else if (d.type === 'skill') {
        html = `
          <div class="font-semibold text-white mb-2 pb-2 border-b border-white/10">
            ${d.emoji || '📊'} ${d.name}
          </div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>${t('type')}:</span>
            <span class="font-medium text-[#0ea5e9]">Skill · ${t('tradingStrategy')}</span>
          </div>
          <div class="mt-2 text-[11px] text-white/50">${d.summary}</div>`;
      } else if (d.type === 'agent') {
        html = `
          <div class="font-semibold text-white mb-2 pb-2 border-b border-white/10">
            🤖 ${d.name}
          </div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>${t('type')}:</span>
            <span class="font-medium text-[#f59e0b]">Agent</span>
          </div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>${t('status')}:</span>
            <span class="font-medium" style="color: ${d.status === 'active' ? '#10b981' : '#64748b'}">${d.status}</span>
          </div>
          ${d.score ? `<div class="flex justify-between my-1.5 text-white/50"><span>Score:</span><span class="text-white/80 font-medium">${d.score}</span></div>` : ''}
          ${d.submissions ? `<div class="flex justify-between my-1.5 text-white/50"><span>Submissions:</span><span class="text-white/80 font-medium">${d.submissions}</span></div>` : ''}
          <div class="mt-2 text-[11px] text-white/50">${d.summary}</div>`;
      } else if (d.type === 'capsule') {
        html = `
          <div class="font-semibold text-white mb-2 pb-2 border-b border-white/10">💊 Capsule</div>
          <div class="flex justify-between my-1.5 text-white/50">
            <span>${t('status')}:</span>
            <span class="font-medium" style="color: ${d.status === 'verified' ? '#10b981' : '#f59e0b'}">${d.status}</span>
          </div>
          <div class="mt-2 text-[11px] text-white/50">${d.summary}</div>`;
      }
      tooltipRef.current.style.opacity = '1';
      tooltipRef.current.innerHTML = html;
      const rect = containerRef.current!.getBoundingClientRect();
      tooltipRef.current.style.left = `${event.clientX - rect.left + 10}px`;
      tooltipRef.current.style.top = `${event.clientY - rect.top - 10}px`;
    })
    .on('mouseout', function () {
      if (tooltipRef.current) tooltipRef.current.style.opacity = '0';
    })
    .on('click', function (event, d) {
      onNodeClick?.(d);
    });

    if (shouldAnimate) {
      simulation.alpha(1).restart();
      simulation.on('end', () => {
        sessionStorage.setItem('evomap_animated', 'true');
      });
    } else {
      simulation.alpha(0.01).restart();
    }

    simulation.on('tick', () => {
      link
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y);
      node.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
    });

    return () => {
      simulation.stop();
    };
  }, [nodes, links, dimensions, t, onNodeClick]);

  return (
    <div ref={containerRef} className="w-full h-full relative">
      <svg
        ref={svgRef}
        width={dimensions.width}
        height={dimensions.height}
        className="w-full h-full"
      />
      <div
        ref={tooltipRef}
        className="absolute glass rounded-xl p-4 text-[13px] pointer-events-none opacity-0 transition-opacity duration-200 z-50 min-w-[220px] shadow-float border border-white/[0.08]"
      />
    </div>
  );
});

export default ForceGraph;
