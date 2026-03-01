/**
 * REPL Command Handlers
 * 从 bin/quantmap.js 抽取的命令处理函数
 * 所有函数接收共享 session context { qep, validator, quantmap }
 */

const { ok, info, warn, err, header, sep, table } = require('./output');

// ── evolve ──────────────────────────────────────────

async function cmdEvolve(ctx, args) {
  let generations = 1;
  const gIdx = args.indexOf('-g');
  if (gIdx >= 0 && args[gIdx + 1]) {
    const n = parseInt(args[gIdx + 1], 10);
    if (!isNaN(n) && n > 0) generations = n;
  }

  header(`QuantMap Evolution — ${generations} generation(s)`);

  for (let i = 0; i < generations; i++) {
    if (generations > 1) {
      info(`Generation ${i + 1}/${generations}`);
      sep();
    }
    try {
      const result = await ctx.quantmap.evolve();
      ok(`Cycle complete — survivors: ${result.survivors}, offspring: ${result.offspring}`);
    } catch (e) {
      err(`Evolution failed: ${e.message}`);
      return;
    }
  }
}

// ── genes list ──────────────────────────────────────

function cmdGenesList(ctx, args) {
  const pool = ctx.qep.loadGenes();

  header('Gene Pool');

  if (pool.length === 0) {
    warn('Empty gene pool. Run "evolve" to generate initial seeds.');
    return;
  }

  // parse --sort
  let sortField = 'sharpe';
  const sortIdx = args.indexOf('--sort');
  if (sortIdx >= 0 && args[sortIdx + 1]) {
    sortField = args[sortIdx + 1];
  }

  pool.sort((a, b) => {
    if (sortField === 'name') return (a.name || '').localeCompare(b.name || '');
    if (sortField === 'winrate') {
      return (b.backtest_score?.win_rate || 0) - (a.backtest_score?.win_rate || 0);
    }
    // default: sharpe
    return (b.backtest_score?.sharpe || -999) - (a.backtest_score?.sharpe || -999);
  });

  const rows = pool.map(g => ({
    id: g.id,
    name: g.name,
    sharpe: g.backtest_score?.sharpe != null ? g.backtest_score.sharpe.toFixed(2) : '—',
    winrate: g.backtest_score?.win_rate != null ? (g.backtest_score.win_rate * 100).toFixed(0) + '%' : '—',
    gen: g.generation != null ? g.generation : '—',
    passed: g.passed ? 'YES' : 'NO'
  }));

  table(rows, [
    { key: 'id',      label: 'ID',      width: 22 },
    { key: 'name',    label: 'Name',    width: 20 },
    { key: 'sharpe',  label: 'Sharpe',  width: 8, align: 'right' },
    { key: 'winrate', label: 'WinRate', width: 8, align: 'right' },
    { key: 'gen',     label: 'Gen',     width: 4, align: 'right' },
    { key: 'passed',  label: 'Pass',    width: 4 }
  ]);

  console.log();
  info(`Total: ${pool.length} genes`);
}

// ── genes show ──────────────────────────────────────

function cmdGenesShow(ctx, args) {
  const id = args[0];
  if (!id) {
    err('Usage: genes show <id>');
    return;
  }

  const pool = ctx.qep.loadGenes();
  const gene = pool.find(g => g.id === id);

  if (!gene) {
    err(`Gene "${id}" not found`);
    return;
  }

  header(`Gene: ${gene.name}`);
  info(`ID:         ${gene.id}`);
  info(`Formula:    ${gene.formula}`);
  info(`Generation: ${gene.generation}`);
  info(`Parameters: ${JSON.stringify(gene.parameters)}`);

  if (gene.backtest_score) {
    sep();
    info(`Sharpe:       ${gene.backtest_score.sharpe?.toFixed(2) || '—'}`);
    info(`Max Drawdown: ${gene.backtest_score.max_drawdown?.toFixed(2) || '—'}`);
    info(`Win Rate:     ${gene.backtest_score.win_rate != null ? (gene.backtest_score.win_rate * 100).toFixed(0) + '%' : '—'}`);
    info(`Passed:       ${gene.passed ? 'YES' : 'NO'}`);
  }

  if (gene.parent_ids) {
    sep();
    info(`Parents: ${gene.parent_ids.join(', ')}`);
  }

  if (gene.last_validated) {
    info(`Last validated: ${gene.last_validated}`);
  }

  // show implementation if exists
  const impl = ctx.qep.loadImplementation(gene.id);
  if (impl) {
    sep();
    info(`Implementation: ${impl.language} (${impl.path})`);
  }

  console.log();
}

// ── genes add ───────────────────────────────────────

function cmdGenesAdd(ctx, args) {
  // parse --name, --formula, --params
  let name = null, formula = null, params = '{}';

  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--name' && args[i + 1])    { name = args[++i]; continue; }
    if (args[i] === '--formula' && args[i + 1])  { formula = args[++i]; continue; }
    if (args[i] === '--params' && args[i + 1])   { params = args[++i]; continue; }
  }

  if (!name) { err('Missing --name'); return; }
  if (!formula) { err('Missing --formula'); return; }

  let parameters;
  try {
    parameters = JSON.parse(params);
  } catch (e) {
    err(`Invalid JSON for --params: ${e.message}`);
    return;
  }

  const id = 'g_' + name.toLowerCase().replace(/[^a-z0-9]+/g, '_');
  const gene = {
    id,
    name,
    formula,
    parameters,
    generation: 0,
    created_at: new Date().toISOString(),
    source: 'manual'
  };

  ctx.qep.storeGene(gene);
  ok(`Gene added: ${id}`);
}

// ── genes remove ────────────────────────────────────

function cmdGenesRemove(ctx, args) {
  const id = args[0];
  if (!id) {
    err('Usage: genes remove <id>');
    return;
  }

  const pool = ctx.qep.loadGenes();
  const index = pool.findIndex(g => g.id === id);

  if (index < 0) {
    err(`Gene "${id}" not found`);
    return;
  }

  pool.splice(index, 1);
  ctx.qep._saveGenes(pool);
  ok(`Removed: ${id}`);
}

// ── validate ────────────────────────────────────────

async function cmdValidate(ctx, args) {
  // parse [id] --market
  let id = null;
  let marketStr = 'AAPL,MSFT,SPY';

  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--market' && args[i + 1]) {
      marketStr = args[++i];
      continue;
    }
    if (!args[i].startsWith('-') && !id) {
      id = args[i];
    }
  }

  const markets = marketStr.split(',').map(s => s.trim());
  const pool = ctx.qep.loadGenes();

  if (pool.length === 0) {
    warn('Empty gene pool. Run "evolve" first.');
    return;
  }

  const targets = id
    ? pool.filter(g => g.id === id)
    : pool;

  if (id && targets.length === 0) {
    err(`Gene "${id}" not found`);
    return;
  }

  header(`Validating ${targets.length} gene(s) on [${markets.join(', ')}]`);

  let passed = 0;
  for (const gene of targets) {
    try {
      const result = await ctx.validator.validate(gene);
      gene.backtest_score = result.score || { sharpe: -999, max_drawdown: -999, win_rate: 0 };
      gene.last_validated = new Date().toISOString();
      gene.passed = result.passed;
      ctx.qep.storeGene(gene);

      if (result.passed) {
        ok(`${gene.name}: Sharpe ${result.score?.sharpe?.toFixed(2) || '—'}`);
        passed++;
      } else {
        warn(`${gene.name}: Sharpe ${result.score?.sharpe?.toFixed(2) || '—'} (failed)`);
      }
    } catch (e) {
      err(`${gene.name}: ${e.message}`);
    }
  }

  sep();
  info(`Result: ${passed}/${targets.length} passed`);
}

// ── status ──────────────────────────────────────────

function cmdStatus(ctx) {
  const pool = ctx.qep.loadGenes();

  header('QuantMap Status');

  if (pool.length === 0) {
    warn('Empty gene pool. Run "evolve" to generate initial seeds.');
    return;
  }

  const passedGenes = pool.filter(g => g.passed);
  const sharpes = pool.map(g => g.backtest_score?.sharpe).filter(s => s != null && s > -999);
  const avgSharpe = sharpes.length > 0 ? sharpes.reduce((a, b) => a + b, 0) / sharpes.length : 0;
  const maxSharpe = sharpes.length > 0 ? Math.max(...sharpes) : 0;
  const generations = pool.map(g => g.generation || 0);
  const maxGen = Math.max(...generations);
  const sources = {};
  pool.forEach(g => {
    const src = g.source || 'seed';
    sources[src] = (sources[src] || 0) + 1;
  });

  info(`Total genes:    ${pool.length}`);
  info(`Passed:         ${passedGenes.length}`);
  info(`Failed:         ${pool.length - passedGenes.length}`);
  sep();
  info(`Avg Sharpe:     ${avgSharpe.toFixed(2)}`);
  info(`Max Sharpe:     ${maxSharpe.toFixed(2)}`);
  info(`Max Generation: ${maxGen}`);
  sep();
  info('Sources:');
  Object.entries(sources).forEach(([src, count]) => {
    info(`  ${src}: ${count}`);
  });

  // Top 3
  if (sharpes.length > 0) {
    sep();
    info('Top 3 genes:');
    const sorted = [...pool]
      .filter(g => g.backtest_score?.sharpe != null)
      .sort((a, b) => (b.backtest_score.sharpe || 0) - (a.backtest_score.sharpe || 0))
      .slice(0, 3);
    sorted.forEach((g, i) => {
      ok(`${i + 1}. ${g.name} (Sharpe: ${g.backtest_score.sharpe.toFixed(2)})`);
    });
  }

  console.log();
}

// ── help ────────────────────────────────────────────

function cmdHelp() {
  header('Available Commands');
  console.log();
  info('status                      Gene pool statistics overview');
  info('evolve [-g <n>]             Run evolution cycle (default: 1 generation)');
  info('genes list [--sort <field>] List all genes (sort: sharpe|winrate|name)');
  info('genes show <id>             Show gene details');
  info('genes add --name <n> --formula <f> [--params <json>]');
  info('                            Add a new gene manually');
  info('genes remove <id>           Remove a gene from the pool');
  info('validate [id] [--market <s>]  Run backtest validation');
  info('help                        Show this help message');
  info('exit                        Exit the REPL');
  console.log();
}

module.exports = {
  cmdEvolve,
  cmdGenesList,
  cmdGenesShow,
  cmdGenesAdd,
  cmdGenesRemove,
  cmdValidate,
  cmdStatus,
  cmdHelp,
};
