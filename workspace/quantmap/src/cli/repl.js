/**
 * QuantMap Interactive REPL
 * readline 驱动的交互式命令行会话
 */

const readline = require('readline');
const { QuantMap } = require('../../index');
const { QEPProtocol } = require('../qep/protocol');
const { BacktestValidator } = require('../backtest/validator');
const { ok, info, header, CYAN, BOLD, DIM, RESET } = require('./output');
const {
  cmdEvolve,
  cmdGenesList,
  cmdGenesShow,
  cmdGenesAdd,
  cmdGenesRemove,
  cmdValidate,
  cmdStatus,
  cmdHelp,
} = require('./commands');
const pkg = require('../../package.json');

// ── 命令路由表 ──────────────────────────────────────

const COMMANDS = [
  'status',
  'evolve',
  'genes list',
  'genes show',
  'genes add',
  'genes remove',
  'validate',
  'help',
  'exit',
];

function matchRoute(input) {
  const trimmed = input.trim();
  if (!trimmed) return null;

  // 按最长前缀匹配（"genes show" 优先于 "genes"）
  const sorted = [...COMMANDS].sort((a, b) => b.length - a.length);
  for (const cmd of sorted) {
    if (trimmed === cmd || trimmed.startsWith(cmd + ' ')) {
      const rest = trimmed.slice(cmd.length).trim();
      const args = rest ? rest.split(/\s+/) : [];
      return { cmd, args };
    }
  }

  return { cmd: '__unknown__', args: [], raw: trimmed };
}

// ── Tab 补全 ────────────────────────────────────────

function completer(ctx, line) {
  const trimmed = line.trimStart();

  // 基因 ID 补全（genes show / genes remove / validate）
  const geneIdPrefixes = ['genes show ', 'genes remove ', 'validate '];
  for (const prefix of geneIdPrefixes) {
    if (trimmed.startsWith(prefix)) {
      const partial = trimmed.slice(prefix.length);
      try {
        const pool = ctx.qep.loadGenes();
        const ids = pool.map(g => g.id).filter(id => id.startsWith(partial));
        const hits = ids.map(id => prefix + id);
        return [hits, line];
      } catch {
        return [[], line];
      }
    }
  }

  // 命令补全
  const hits = COMMANDS.filter(c => c.startsWith(trimmed));
  return [hits.length ? hits : COMMANDS, line];
}

// ── 欢迎信息 ────────────────────────────────────────

function printBanner(ctx) {
  console.log();
  console.log(`  ${BOLD}QuantMap v${pkg.version}${RESET} ${DIM}— Quantitative Strategy Evolution Network${RESET}`);

  try {
    const pool = ctx.qep.loadGenes();
    const passed = pool.filter(g => g.passed).length;
    console.log(`  ${DIM}Gene pool: ${pool.length} genes, ${passed} passed${RESET}`);
  } catch {
    // silent
  }

  console.log(`  ${DIM}Type "help" for available commands, "exit" to quit.${RESET}`);
  console.log();
}

// ── REPL 主循环 ─────────────────────────────────────

function startRepl() {
  // 创建持久 session context
  const ctx = {
    qep: new QEPProtocol(),
    validator: new BacktestValidator(),
    quantmap: new QuantMap(),
  };

  printBanner(ctx);

  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout,
    prompt: `${CYAN}quantmap>${RESET} `,
    completer: (line) => completer(ctx, line),
  });

  rl.prompt();

  rl.on('line', async (line) => {
    const route = matchRoute(line);

    if (!route) {
      rl.prompt();
      return;
    }

    try {
      switch (route.cmd) {
        case 'status':
          cmdStatus(ctx);
          break;
        case 'evolve':
          await cmdEvolve(ctx, route.args);
          break;
        case 'genes list':
          cmdGenesList(ctx, route.args);
          break;
        case 'genes show':
          cmdGenesShow(ctx, route.args);
          break;
        case 'genes add':
          cmdGenesAdd(ctx, route.args);
          break;
        case 'genes remove':
          cmdGenesRemove(ctx, route.args);
          break;
        case 'validate':
          await cmdValidate(ctx, route.args);
          break;
        case 'help':
          cmdHelp();
          break;
        case 'exit':
          console.log('  Bye.');
          rl.close();
          return;
        default:
          console.log(`  Unknown command: "${route.raw}". Type "help" for available commands.`);
          break;
      }
    } catch (e) {
      console.error(`  Error: ${e.message}`);
    }

    rl.prompt();
  });

  rl.on('close', () => {
    process.exit(0);
  });
}

module.exports = { startRepl };
