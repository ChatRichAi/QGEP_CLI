#!/usr/bin/env node
/**
 * QuantMap - Quantitative Strategy Evolution Network
 * 量化策略进化网络主入口
 *
 * EvoMap 协议对齐:
 *   Gene  = 策略模板 (repair/optimize/innovate)
 *   Capsule = Gene 执行后的验证结果
 *   Skill = 交易策略 (workspace/skills/*)
 *   Agent = 运行 Skill → 检测信号 → 应用 Gene → 发布 Capsule
 */

const { QEPProtocol } = require('./src/qep/protocol');
const path = require('path');
const fs = require('fs');

class QuantMap {
  constructor(options = {}) {
    this.qep = new QEPProtocol(options.assetsDir || './assets/qep');
    this.skillsDir = options.skillsDir || path.join(__dirname, '..', 'skills');
    this.generation = 0;
  }

  /**
   * 运行进化循环 (EvoMap 对齐)
   *
   * 旧逻辑 (已删除): 加载公式基因 → 回测 → 淘汰 → 交叉繁衍
   * 新逻辑: 扫描 Skill 日志 → 匹配 Gene → 应用策略 → 产出 Capsule
   */
  async evolve() {
    console.log('='.repeat(60));
    console.log('QuantMap EvoMap Evolution Cycle');
    console.log('='.repeat(60));
    console.log(`Generation: ${this.generation}`);
    console.log(`Timestamp: ${new Date().toISOString()}`);
    console.log();

    // 1. 加载 EvoMap Gene 池
    const genes = this.qep.loadGenes();
    console.log(`Gene pool: ${genes.length} genes (EvoMap v1.5.0)`);

    if (genes.length === 0) {
      console.log('Warning: No genes loaded. Check assets/qep/genes.json');
      return { generation: this.generation, matched: 0, applied: 0 };
    }

    // 按类别统计
    const categories = {};
    for (const gene of genes) {
      const cat = gene.category || 'unknown';
      categories[cat] = (categories[cat] || 0) + 1;
    }
    console.log(`  Categories: ${JSON.stringify(categories)}`);

    // 2. 扫描 Skill 执行信号
    console.log('\nScanning Skill signals...');
    const signals = this._scanSkillSignals();
    console.log(`  Detected signals: ${JSON.stringify(signals)}`);

    if (signals.length === 0) {
      console.log('  No signals detected. System healthy.');
      this.generation++;
      return { generation: this.generation, matched: 0, applied: 0 };
    }

    // 3. 信号 → Gene 匹配
    console.log('\nMatching signals to Genes...');
    const matchedGenes = this._matchGenes(genes, signals);
    console.log(`  Matched ${matchedGenes.length} Gene(s)`);

    // 4. 应用 Gene strategy + 产出 Capsule
    let applied = 0;
    for (const { gene, matchedSignals } of matchedGenes) {
      console.log(`\n  Applying Gene: ${gene.id} (${gene.category})`);
      console.log(`    Summary: ${gene.summary}`);
      console.log(`    Matched signals: ${JSON.stringify(matchedSignals)}`);

      // 打印 strategy 步骤
      console.log('    Strategy:');
      for (let i = 0; i < gene.strategy.length; i++) {
        console.log(`      ${i + 1}. ${gene.strategy[i]}`);
      }

      // 运行 validation
      const validationPassed = this._runValidation(gene);

      // 产出 Capsule
      const capsule = {
        type: 'Capsule',
        gene_id: gene.id,
        trigger: matchedSignals.join(', '),
        outcome: validationPassed
          ? `Gene ${gene.id} applied successfully`
          : `Gene ${gene.id} validation failed`,
        confidence: validationPassed ? 0.9 : 0.3,
        success: validationPassed,
        success_streak: validationPassed ? 1 : 0,
        env_fingerprint: { node: process.version, platform: process.platform },
        created_at: new Date().toISOString(),
      };

      this.qep.storeCapsule(capsule);
      console.log(`    Capsule: ${validationPassed ? 'SUCCESS' : 'FAILED'}`);

      if (validationPassed) applied++;
    }

    this.generation++;

    // 5. 统计
    console.log('\n' + '='.repeat(60));
    console.log('Evolution Summary');
    console.log('='.repeat(60));
    console.log(`Signals: ${signals.length}`);
    console.log(`Genes matched: ${matchedGenes.length}`);
    console.log(`Successfully applied: ${applied}`);
    console.log(`Generation: ${this.generation}`);

    return {
      generation: this.generation,
      signals: signals.length,
      matched: matchedGenes.length,
      applied,
    };
  }

  /**
   * 扫描 Skill 执行信号
   */
  _scanSkillSignals() {
    const signals = [];

    if (!fs.existsSync(this.skillsDir)) return signals;

    const skillDirs = fs.readdirSync(this.skillsDir).filter(name => {
      const p = path.join(this.skillsDir, name);
      return fs.statSync(p).isDirectory();
    });

    for (const skillName of skillDirs) {
      const configPath = path.join(this.skillsDir, skillName, 'config.json');
      if (!fs.existsSync(configPath)) continue;

      try {
        const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));

        if (config.status === 'error') signals.push('skill_crash');
        if (config.last_error) {
          const err = config.last_error.toLowerCase();
          if (err.includes('timeout')) signals.push('api_timeout');
          if (err.includes('parse') || err.includes('json')) signals.push('parse_error');
          if (err.includes('import')) signals.push('import_error');
          if (err.includes('rate') && err.includes('limit')) signals.push('rate_limit');
        }
      } catch {
        signals.push('parse_error');
      }
    }

    return [...new Set(signals)];
  }

  /**
   * 信号 → Gene 匹配 (EvoMap 核心)
   */
  _matchGenes(genes, signals) {
    const matched = [];
    const signalSet = new Set(signals);

    for (const gene of genes) {
      const geneSignals = gene.signals_match || [];
      const overlap = geneSignals.filter(s => signalSet.has(s));

      if (overlap.length > 0) {
        matched.push({ gene, matchedSignals: overlap, score: overlap.length });
      }
    }

    // 按匹配度排序
    matched.sort((a, b) => b.score - a.score);
    return matched;
  }

  /**
   * 运行 Gene 的 validation 命令
   */
  _runValidation(gene) {
    const validationCmds = gene.validation || [];
    if (validationCmds.length === 0) return true;

    const { execSync } = require('child_process');

    for (const cmd of validationCmds) {
      try {
        execSync(cmd, { timeout: 30000, stdio: 'pipe' });
      } catch {
        return false;
      }
    }
    return true;
  }
}

module.exports = { QuantMap };
