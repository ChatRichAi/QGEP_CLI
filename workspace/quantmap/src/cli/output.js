/**
 * CLI Output Utilities
 * 统一的彩色终端输出工具
 */

const GREEN  = '\x1b[32m';
const YELLOW = '\x1b[33m';
const RED    = '\x1b[31m';
const CYAN   = '\x1b[36m';
const DIM    = '\x1b[2m';
const BOLD   = '\x1b[1m';
const RESET  = '\x1b[0m';

function ok(msg)   { console.log(`  ${GREEN}✓${RESET} ${msg}`); }
function info(msg) { console.log(`  ${DIM}→${RESET} ${msg}`); }
function warn(msg) { console.log(`  ${YELLOW}⚠${RESET} ${msg}`); }
function err(msg)  { console.error(`  ${RED}✗${RESET} ${msg}`); }

function header(title) {
  const line = '─'.repeat(50);
  console.log(`\n${CYAN}${line}${RESET}`);
  console.log(`${BOLD}  ${title}${RESET}`);
  console.log(`${CYAN}${line}${RESET}`);
}

function sep() {
  console.log(`${DIM}${'─'.repeat(50)}${RESET}`);
}

/**
 * 简单表格渲染
 * @param {Array<Object>} data - 数据行
 * @param {Array<{key:string, label:string, width?:number, align?:string}>} columns
 */
function table(data, columns) {
  if (!data || data.length === 0) {
    info('(empty)');
    return;
  }

  // 计算列宽
  const widths = columns.map(col => {
    const headerLen = col.label.length;
    const maxDataLen = Math.max(...data.map(row => {
      const val = row[col.key];
      return val != null ? String(val).length : 0;
    }));
    return col.width || Math.max(headerLen, maxDataLen) + 2;
  });

  // 表头
  const headerLine = columns.map((col, i) =>
    pad(col.label, widths[i], col.align)
  ).join('  ');
  console.log(`  ${BOLD}${headerLine}${RESET}`);

  // 分隔线
  const divider = widths.map(w => '─'.repeat(w)).join('──');
  console.log(`  ${DIM}${divider}${RESET}`);

  // 数据行
  for (const row of data) {
    const line = columns.map((col, i) => {
      const val = row[col.key] != null ? String(row[col.key]) : '—';
      return pad(val, widths[i], col.align);
    }).join('  ');
    console.log(`  ${line}`);
  }
}

function pad(str, width, align = 'left') {
  if (str.length >= width) return str.slice(0, width);
  const gap = width - str.length;
  if (align === 'right') return ' '.repeat(gap) + str;
  return str + ' '.repeat(gap);
}

module.exports = { ok, info, warn, err, header, sep, table, GREEN, YELLOW, RED, CYAN, DIM, BOLD, RESET };
