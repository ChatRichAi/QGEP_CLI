/**
 * QEP - Quant Evolution Protocol
 * 量化策略进化协议 - 对齐 EvoMap v1.5.0
 *
 * Gene  = 策略模板 (repair/optimize/innovate)
 * Capsule = Gene 执行验证结果
 */

const fs = require('fs');
const path = require('path');

class QEPProtocol {
  constructor(baseDir = './assets/qep') {
    this.baseDir = baseDir;
    this.genesFile = path.join(baseDir, 'genes.json');
    this.capsulesFile = path.join(baseDir, 'capsules.jsonl');
    this.eventsFile = path.join(baseDir, 'events.jsonl');

    this._ensureDirs();
  }

  _ensureDirs() {
    if (!fs.existsSync(this.baseDir)) {
      fs.mkdirSync(this.baseDir, { recursive: true });
    }
  }

  // ==================== Gene 管理 ====================

  /**
   * 加载所有 Gene (EvoMap v1.5.0 格式)
   */
  loadGenes() {
    if (!fs.existsSync(this.genesFile)) return [];
    const data = fs.readFileSync(this.genesFile, 'utf8');
    if (!data.trim()) return [];

    const parsed = JSON.parse(data);

    // 支持 { version, genes: [...] } 和 [...] 两种格式
    if (Array.isArray(parsed)) return parsed;
    if (parsed.genes && Array.isArray(parsed.genes)) return parsed.genes;
    return [];
  }

  /**
   * 存储/更新 Gene
   */
  storeGene(gene) {
    const data = this._loadGenesRaw();
    const genes = data.genes || [];

    const existingIndex = genes.findIndex(g => g.id === gene.id);
    if (existingIndex >= 0) {
      genes[existingIndex] = gene;
    } else {
      genes.push(gene);
    }

    data.genes = genes;
    this._saveGenesRaw(data);
    return gene;
  }

  /**
   * 按信号匹配 Gene (EvoMap 核心)
   */
  matchGenes(signals) {
    const genes = this.loadGenes();
    const signalSet = new Set(signals);
    const matched = [];

    for (const gene of genes) {
      const geneSignals = gene.signals_match || [];
      const overlap = geneSignals.filter(s => signalSet.has(s));
      if (overlap.length > 0) {
        matched.push({ gene, matchedSignals: overlap, score: overlap.length });
      }
    }

    matched.sort((a, b) => b.score - a.score);
    return matched;
  }

  // ==================== Capsule 管理 ====================

  /**
   * 存储 Capsule (追加到 capsules.jsonl)
   */
  storeCapsule(capsule) {
    const record = {
      ...capsule,
      stored_at: new Date().toISOString(),
    };
    fs.appendFileSync(this.capsulesFile, JSON.stringify(record) + '\n');
    return record;
  }

  /**
   * 加载所有 Capsule
   */
  loadCapsules() {
    if (!fs.existsSync(this.capsulesFile)) return [];
    const lines = fs.readFileSync(this.capsulesFile, 'utf8').trim().split('\n');
    return lines
      .filter(line => line.trim())
      .map(line => JSON.parse(line));
  }

  /**
   * 获取指定 Gene 的所有 Capsule
   */
  getCapsulesByGene(geneId) {
    return this.loadCapsules().filter(c => c.gene_id === geneId);
  }

  // ==================== Event 管理 ====================

  /**
   * 记录进化事件
   */
  recordEvent(event) {
    const record = {
      ...event,
      stored_at: new Date().toISOString(),
    };
    fs.appendFileSync(this.eventsFile, JSON.stringify(record) + '\n');
    return record;
  }

  /**
   * 获取事件历史
   */
  getEventHistory(geneId) {
    if (!fs.existsSync(this.eventsFile)) return [];
    const lines = fs.readFileSync(this.eventsFile, 'utf8').trim().split('\n');
    return lines
      .filter(line => line.trim())
      .map(line => JSON.parse(line))
      .filter(record => !geneId || record.gene_id === geneId);
  }

  // ==================== 内部方法 ====================

  _loadGenesRaw() {
    if (!fs.existsSync(this.genesFile)) return { version: 1, genes: [] };
    const raw = fs.readFileSync(this.genesFile, 'utf8');
    if (!raw.trim()) return { version: 1, genes: [] };

    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) return { version: 1, genes: parsed };
    return parsed;
  }

  _saveGenesRaw(data) {
    fs.writeFileSync(this.genesFile, JSON.stringify(data, null, 2));
  }
}

module.exports = { QEPProtocol };
