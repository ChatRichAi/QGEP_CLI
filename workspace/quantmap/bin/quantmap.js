#!/usr/bin/env node
/**
 * QuantMap CLI
 * 量化策略进化网络 — 命令行入口
 */

const { Command } = require('commander');
const { startRepl } = require('../src/cli/repl');

const pkg = require('../package.json');

const program = new Command();

program
  .name('quantmap')
  .description('Quantitative Strategy Evolution Network')
  .version(pkg.version);

program
  .command('start')
  .description('Enter interactive REPL mode')
  .action(() => startRepl());

// 无子命令时默认进入 REPL
program.action(() => startRepl());

program.parse(process.argv);
