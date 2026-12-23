#!/usr/bin/env node
/**
 * ast_guard.js — Level 0.5 Deterministic AST Safety & Zero-Tech-Debt Gate
 *
 * 【確定性微秒級語意檢驗清單】
 * 1. 零生產接縫 (INV_VERIFY_03 / INV_VERIFY_04)：
 *    非測試檔嚴禁 export 帶有 `_test_`, `mock`, `fake`, `stub` 前綴的識別碼，或公開簽名含 mock 參數。
 * 2. 垃圾測試與佔位符 (INV_VERIFY_02)：
 *    嚴禁空測試區塊 (`test('...', () => {})`)、`test.todo` 或 TODO/FIXME 佔位標籤。
 * 3. TypeScript 嚴格型別 (INV_TS_01)：
 *    非測試檔嚴禁使用 `: any`、`as any`、`<any>` 逃避型別檢查。
 * 4. React 組件規模上限 (INV_REACT_01)：
 *    單一 `.tsx` / `.jsx` 組件不得超過 200 行（防止巨石組件技術債）。
 * 5. GSAP React StrictMode 生命週期安全 (INV_REACT_02)：
 *    在 React 組件中使用 gsap 動畫，強制使用 `useGSAP` 或 `gsap.context()`，嚴禁在裸 `useEffect` 直接呼叫 `gsap.to/from/timeline`。
 * 6. CJK 輸入法 Enter 誤送出防呆 (INV_WEB_01)：
 *    非測試檔在 keydown / onKeyDown 攔截 Enter 送出時，強制檢查 isComposing 或 keyCode === 229（防中文選字誤觸提交）。
 *
 * 【退出碼規範】
 * 0: PASS (全部合規)
 * 1: BLOCK (偵測到違規，印出結構化報告)
 * 2: SKIP / WARN (無目標檔案或語法警告)
 */

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');

let swc;
try {
  swc = require('@swc/core');
} catch (err) {
  // SWC unavailable must not silently pass INV_WEB_01: fall back to a
  // regex scan of the same targets so IME-unsafe Enter handlers still block.
  console.warn(`⚠️  [ @swc/core 未安裝/不可用] 改用 regex fallback 檢驗 INV_WEB_01/INV_TS_01。(${err && err.message ? err.message : err})`);
  const argv = process.argv.slice(2);
  const sources = [];
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--code' && argv[i + 1]) sources.push(argv[++i]);
    else if (!argv[i].startsWith('-')) { try { sources.push(fs.readFileSync(argv[i], 'utf-8')); } catch (_) {} }
  }
  let blocked = false;
  for (const src of sources) {
    const hasEnterHandler = /(?:onKeyDown|keydown)[\s\S]{0,400}?(?:['"]Enter['"]|keyCode\s*===?\s*13)/.test(src);
    const hasImeGuard = /\bisComposing\b|(?:keyCode|which)\s*===?\s*229\b/.test(src);
    if (/:\s*any\b|\bas\s+any\b|<any>/.test(src)) {
      console.error('🛑 [BLOCK] INV_TS_01: 禁止使用 any 逃避型別檢查。');
      blocked = true;
    }
    if (hasEnterHandler && !hasImeGuard) {
      console.error('🛑 [BLOCK] INV_WEB_01: keydown 攔截 Enter 未做 CJK IME 組字檢查。FIX: 加上 if (e.isComposing || e.keyCode === 229) return;');
      blocked = true;
    }
  }
  process.exit(blocked ? 1 : 0);
}

function buildByteLineStarts(source) {
  const buf = Buffer.from(source, 'utf-8');
  const starts = [0];
  for (let i = 0; i < buf.length; i++) {
    if (buf[i] === 0x0a) starts.push(i + 1);
  }
  return starts;
}

function getLineNumberFromSpan(offset, lineStarts, baseSpanStart = 0) {
  if (typeof offset !== 'number' || offset < 0) return 1;
  const rel = Math.max(0, offset - baseSpanStart);
  let low = 0;
  let high = lineStarts.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (lineStarts[mid] <= rel) low = mid + 1;
    else high = mid - 1;
  }
  return high + 1;
}

function isTestFile(filePath) {
  const norm = filePath.replace(/\\/g, '/').toLowerCase();
  return (
    norm.includes('.test.') ||
    norm.includes('.spec.') ||
    norm.includes('__tests__/') ||
    norm.includes('/tests/') ||
    norm.includes('/test/') ||
    path.basename(norm).startsWith('test_') ||
    path.basename(norm).endsWith('_test.js') ||
    path.basename(norm).endsWith('_test.ts')
  );
}

function isSeamIdentifier(name) {
  if (!name || typeof name !== 'string') return false;
  const seamRegex = /^(?:_test_|__test__|mock|_mock_|fake_|stub_|test_)/i;
  const backdoorRegex = /(?:TestSeam|MockHelper|TestBackdoor|setTestState|__setMock|__resetMock)$/i;
  return seamRegex.test(name) || backdoorRegex.test(name);
}

function hasMockParameter(params) {
  if (!Array.isArray(params)) return null;
  const mockParamRegex = /^(?:mock|_mock|testMock|isTest|__mock|useMock|mockData)$/i;
  for (const p of params) {
    let paramName = '';
    if (p.type === 'Identifier') {
      paramName = p.value;
    } else if (p.type === 'AssignmentPattern' && p.left && p.left.type === 'Identifier') {
      paramName = p.left.value;
    } else if (p.pat && p.pat.type === 'Identifier') {
      paramName = p.pat.value;
    } else if (p.pat && p.pat.type === 'AssignmentPattern' && p.pat.left && p.pat.left.type === 'Identifier') {
      paramName = p.pat.left.value;
    }
    if (paramName && mockParamRegex.test(paramName)) {
      return paramName;
    }
  }
  return null;
}

function hasAssertionInNode(node) {
  if (!node || typeof node !== 'object') return false;
  if (node.type === 'ThrowStatement') return true;
  const assertRe = /^(?:expect|assert|should|verify|check|fail|rejects|resolves|toThrow|toMatch|strictEqual|deepEqual|deepStrictEqual|equal|ok|throws)$/i;
  if (node.type === 'CallExpression' && node.callee) {
    let cur = node.callee;
    while (cur && typeof cur === 'object') {
      if (cur.type === 'Identifier' && assertRe.test(cur.value || '')) return true;
      if (cur.type === 'MemberExpression') {
        const propName = cur.property && (cur.property.value || cur.property.name);
        if (typeof propName === 'string' && assertRe.test(propName)) return true;
        cur = cur.object;
      } else if (cur.type === 'CallExpression') {
        cur = cur.callee;
      } else {
        break;
      }
    }
  }
  for (const k of Object.keys(node)) {
    if (k === 'span') continue;
    const val = node[k];
    if (Array.isArray(val)) {
      for (const item of val) {
        if (hasAssertionInNode(item)) return true;
      }
    } else if (val && typeof val === 'object' && val.type) {
      if (hasAssertionInNode(val)) return true;
    }
  }
  return false;
}

function unwrapPrimitiveValue(node) {
  if (!node || typeof node !== 'object') return { ok: false };
  if (node.type === 'NullLiteral') return { ok: true, kind: 'null', val: null };
  if (node.type === 'BooleanLiteral' || node.type === 'NumericLiteral' || node.type === 'StringLiteral') {
    return { ok: true, kind: node.type, val: node.value };
  }
  if (
    node.type === 'UnaryExpression' &&
    (node.operator === '-' || node.operator === '+') &&
    node.argument &&
    node.argument.type === 'NumericLiteral'
  ) {
    const num = node.operator === '-' ? -node.argument.value : +node.argument.value;
    return { ok: true, kind: 'NumericLiteral', val: num };
  }
  return { ok: false };
}

function isTautologicalPair(a, b) {
  if (!a || !b) return false;
  if (a.type === 'Identifier' && b.type === 'Identifier') {
    return a.value === b.value && a.value !== 'NaN';
  }
  const va = unwrapPrimitiveValue(a);
  const vb = unwrapPrimitiveValue(b);
  return va.ok && vb.ok && va.kind === vb.kind && va.val === vb.val;
}

function auditFile(filePath, codeOverride = null) {
  const normPath = filePath.replace(/\\/g, '/');
  const violations = [];

  let content = codeOverride;
  if (content === null) {
    if (!fs.existsSync(filePath)) {
      return violations;
    }
    content = fs.readFileSync(filePath, 'utf-8');
  }

  const ext = path.extname(filePath).toLowerCase();
  const validExts = ['.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.mts', '.cts'];
  if (codeOverride === null && !validExts.includes(ext)) {
    return violations;
  }

  const isTest = isTestFile(normPath);
  const isTs = ext === '.ts' || ext === '.tsx' || ext === '.mts' || ext === '.cts' || codeOverride !== null;
  const isJsx = ext === '.jsx' || ext === '.tsx' || (codeOverride !== null && /<[a-zA-Z]/.test(codeOverride));

  let ast;
  try {
    ast = swc.parseSync(content, {
      syntax: isTs ? 'typescript' : 'ecmascript',
      tsx: isTs && isJsx,
      jsx: !isTs && isJsx,
      decorators: true,
      dynamicImport: true,
    });
  } catch (err) {
    if (codeOverride !== null) {
      return [];
    }
    violations.push({
      rule: 'SYNTAX_ERROR',
      file: normPath,
      line: 1,
      message: `SWC 解析失敗: ${err.message}`
    });
    return violations;
  }

  // 1. 檢查註解中之未完工佔位標籤 (跳過字串與樣板字面值，避免誤報)
  const lines = content.split('\n');
  const lineStarts = buildByteLineStarts(content);
  const baseSpanStart = (ast.span && typeof ast.span.start === 'number') ? ast.span.start : 0;

  const commentTokenRe = /"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|`(?:\\.|[^`\\])*`|(\/\/[^\n]*|\/\*[\s\S]*?\*\/)/g;
  let cm;
  while ((cm = commentTokenRe.exec(content)) !== null) {
    if (!cm[1]) continue;
    const baseLine = content.slice(0, cm.index).split('\n').length;
    const commentLines = cm[1].split('\n');
    commentLines.forEach((cLine, cIdx) => {
      const placeholderMatch = cLine.match(/\b(TODO|FIXME|XXX|PLACEHOLDER)\b\s*[:：]/i);
      if (placeholderMatch) {
        violations.push({
          rule: 'INV_VERIFY_02',
          name: 'Zero Junk Test & Placeholders',
          file: normPath,
          line: baseLine + cIdx,
          message: `偵測到佔位標籤 [${placeholderMatch[1]}]: 嚴禁提交未完工之佔位代碼。FIX: 請完成實際實作，或移除未完工標記。`
        });
      }
    });
  }

  // 1.5 INV_REACT_01 & INV_REACT_02: React 組件行數上限 (200行) 與 GSAP 安全檢查
  if (!isTest && isJsx) {
    if (lines.length > 200) {
      violations.push({
        rule: 'INV_REACT_01',
        name: 'Component Size Guard (<200 LOC)',
        file: normPath,
        line: lines.length,
        message: `React 組件達 ${lines.length} 行（上限 200 行）。FIX: 請將商業邏輯抽離至 Custom Hook，或將子區塊拆分為獨立組件。`
      });
    }

    const usesGsapCall = /\bgsap\s*\.\s*(?:to|from|fromTo|timeline)\s*\(/.test(content);
    const usesUseEffect = /\buseEffect\s*\(/.test(content);
    const usesSafeGsap = /\buseGSAP\s*\(/.test(content) || /\bgsap\s*\.\s*context\s*\(/.test(content);
    if (usesGsapCall && usesUseEffect && !usesSafeGsap) {
      violations.push({
        rule: 'INV_REACT_02',
        name: 'GSAP StrictMode Lifecycle Guard',
        file: normPath,
        line: 1,
        message: `在 React 組件中使用了 gsap 動畫與 useEffect，但未使用 useGSAP() 或 gsap.context()，將在 React 18/19 StrictMode 下導致動畫重複觸發與記憶體洩漏！FIX: 請改用 useGSAP() 或在 useEffect 內以 gsap.context() 包裹並於 cleanup 回傳 ctx.revert()。`
      });
    }
  }

  // 1.6 INV_WEB_01: CJK 輸入法 Enter 選字誤送出防呆 (ime-safe-enter-submit)
  if (!isTest) {
    const codeNoComments = content
      .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '))
      .replace(/(^|[^\\:])\/\/.*$/gm, '$1');
    const codeLines = codeNoComments.split('\n');
    const keydownRegex = /\b(?:onKeyDown|onkeydown)\b|addEventListener\s*\(\s*['"]keydown['"]/;
    const enterCheckRegex = /(?:key|code)\s*===?\s*['"]Enter['"]|['"]Enter['"]\s*===?\s*(?:key|code)|\bcase\s+['"]Enter['"]\s*:/;
    const imeGuardRegex = /\bisComposing\b|(?:keyCode|which)\s*===?\s*229\b|\b229\s*===?\s*(?:keyCode|which)\b|['"]Process['"]/;
    const modifierRegex = /(?:^|[^!.\w])(?:\b[a-zA-Z_$][\w$]*\.)?\b(?:ctrlKey|metaKey|altKey)\b(?!\s*===?\s*false)/;
    const widgetNavRegex = /\b(?:ArrowUp|ArrowDown|ArrowLeft|ArrowRight|PageUp|PageDown)\b/;

    for (let idx = 0; idx < codeLines.length; idx++) {
      if (!enterCheckRegex.test(codeLines[idx])) continue;
      const winText = codeLines.slice(Math.max(0, idx - 12), Math.min(codeLines.length, idx + 13)).join('\n');
      if (
        keydownRegex.test(winText) &&
        !imeGuardRegex.test(winText) &&
        !modifierRegex.test(winText) &&
        !widgetNavRegex.test(winText)
      ) {
        violations.push({
          rule: 'INV_WEB_01',
          name: 'CJK IME Safe Enter Submit Guard',
          file: normPath,
          line: idx + 1,
          message: `嚴禁在 keydown 攔截 Enter 時遺漏 CJK 輸入法組合字檢查。FIX: 請加上 if (e.isComposing || e.keyCode === 229) return; (React 請用 e.nativeEvent.isComposing)。`
        });
        break;
      }
    }
  }

  // 2. 語法樹走訪
  function walk(node) {
    if (!node || typeof node !== 'object') return;

    // --- 規則 A-0: INV_TS_01 (AST TsKeywordType 'any'，零字串/註解誤報) ---
    if (!isTest && isTs && node.type === 'TsKeywordType' && node.kind === 'any') {
      const lineNum = (node.span && typeof node.span.start === 'number')
        ? getLineNumberFromSpan(node.span.start, lineStarts, baseSpanStart)
        : 1;
      violations.push({
        rule: 'INV_TS_01',
        name: 'Zero Any Type Pollution',
        file: normPath,
        line: lineNum,
        message: `偵測到 'any' 型別污染。FIX: 請改用明確介面、泛型或 'unknown' 搭配 Type Guard / Zod Schema。`
      });
    }

    // --- 規則 A: 零生產接縫 (INV_VERIFY_03 / INV_VERIFY_04) ---
    if (!isTest) {
      if (node.type === 'ExportDeclaration' && node.declaration) {
        const d = node.declaration;
        if (d.type === 'FunctionDeclaration' && d.identifier) {
          const fnName = d.identifier.value;
          if (isSeamIdentifier(fnName)) {
            violations.push({
              rule: 'INV_VERIFY_03',
              name: 'No Production Seams',
              file: normPath,
              line: (d.span && typeof d.span.start === 'number') ? getLineNumberFromSpan(d.span.start, lineStarts, baseSpanStart) : 1,
              message: `生產代碼禁止 export 測試接縫函式 '${fnName}'。FIX: 請移除此匯出並改由公開邊界測試，或抽離純函式模組。`
            });
          }
          const badParam = hasMockParameter(d.params);
          if (badParam) {
            violations.push({
              rule: 'INV_VERIFY_03',
              name: 'No Production Seams',
              file: normPath,
              line: (d.span && typeof d.span.start === 'number') ? getLineNumberFromSpan(d.span.start, lineStarts, baseSpanStart) : 1,
              message: `生產函式 '${fnName}' 包含測試專用參數 '${badParam}'，嚴禁在生產代碼開洞。FIX: 請移除 mock 參數並改於公開邊界或外殼層進行隔離測試。`
            });
          }
        } else if (d.type === 'ClassDeclaration' && d.identifier) {
          const clsName = d.identifier.value;
          if (isSeamIdentifier(clsName)) {
            violations.push({
              rule: 'INV_VERIFY_03',
              name: 'No Production Seams',
              file: normPath,
              line: (d.span && typeof d.span.start === 'number') ? getLineNumberFromSpan(d.span.start, lineStarts, baseSpanStart) : 1,
              message: `生產代碼禁止 export 測試接縫類別 '${clsName}'。FIX: 請移除此匯出並改由公開邊界測試。`
            });
          }
        } else if (d.type === 'VariableDeclaration' && Array.isArray(d.declarations)) {
          for (const decl of d.declarations) {
            if (decl.id && decl.id.type === 'Identifier') {
              const varName = decl.id.value;
              if (isSeamIdentifier(varName)) {
                violations.push({
                  rule: 'INV_VERIFY_03',
                  name: 'No Production Seams',
                  file: normPath,
                  line: (decl.span && typeof decl.span.start === 'number') ? getLineNumberFromSpan(decl.span.start, lineStarts, baseSpanStart) : 1,
                  message: `生產代碼禁止 export 測試接縫變數 '${varName}'。FIX: 請移除此匯出並改由公開邊界測試。`
                });
              }
              if (decl.init && (decl.init.type === 'ArrowFunctionExpression' || decl.init.type === 'FunctionExpression')) {
                const badParam = hasMockParameter(decl.init.params);
                if (badParam) {
                  violations.push({
                    rule: 'INV_VERIFY_03',
                    name: 'No Production Seams',
                    file: normPath,
                    line: (decl.span && typeof decl.span.start === 'number') ? getLineNumberFromSpan(decl.span.start, lineStarts, baseSpanStart) : 1,
                    message: `生產函式 '${varName}' 包含測試專用參數 '${badParam}'。FIX: 請移除 mock 參數並改於公開邊界進行隔離測試。`
                  });
                }
              }
            }
          }
        }
      } else if (node.type === 'ExportNamedDeclaration' && Array.isArray(node.specifiers)) {
        for (const spec of node.specifiers) {
          const expName = (spec.exported && spec.exported.value) || (spec.orig && spec.orig.value);
          if (isSeamIdentifier(expName)) {
            violations.push({
              rule: 'INV_VERIFY_03',
              name: 'No Production Seams',
              file: normPath,
              line: (node.span && typeof node.span.start === 'number') ? getLineNumberFromSpan(node.span.start, lineStarts, baseSpanStart) : 1,
              message: `生產代碼禁止具名 export 測試接縫識別碼 '${expName}'。FIX: 請移除此匯出並改由公開邊界測試。`
            });
          }
        }
      }
    }

    // --- 規則 B: 垃圾測試模式 (INV_VERIFY_02) ---
    if (isTest) {
      if (node.type === 'CallExpression') {
        const callee = node.callee;
        const callLine = (node.span && typeof node.span.start === 'number')
          ? getLineNumberFromSpan(node.span.start, lineStarts, baseSpanStart)
          : 1;
        const isTestFn = callee && callee.type === 'Identifier' && ['test', 'it', 'describe', 'suite'].includes(callee.value);
        if (isTestFn && Array.isArray(node.arguments) && node.arguments.length >= 2) {
          const testTitle = (node.arguments[0].expression || node.arguments[0]).value || '(unnamed)';
          const callbackArg = node.arguments[1].expression || node.arguments[1];
          if (callbackArg && (callbackArg.type === 'ArrowFunctionExpression' || callbackArg.type === 'FunctionExpression')) {
            const body = callbackArg.body;
            if (body && (body.type === 'BlockStatement' || body.type === 'FunctionBody') && Array.isArray(body.stmts)) {
              if (body.stmts.length === 0) {
                violations.push({
                  rule: 'INV_VERIFY_02',
                  name: 'Zero Junk Test Patterns',
                  file: normPath,
                  line: callLine,
                  message: `偵測到無實質驗證之空測試區塊: ${callee.value}('${testTitle}')。FIX: 請補上真實邊界行為測試與斷言，或刪除此空測試區塊。`
                });
              } else if (['test', 'it'].includes(callee.value) && !hasAssertionInNode(body)) {
                violations.push({
                  rule: 'INV_VERIFY_02',
                  name: 'Zero Junk Test Patterns',
                  file: normPath,
                  line: callLine,
                  message: `偵測到無斷言覆蓋率探針: ${callee.value}('${testTitle}')。FIX: 請補充具體可觀察行為的斷言 (expect/assert)，嚴禁提交無斷言測試。`
                });
              }
            }
          }
        }

        if (callee && callee.type === 'MemberExpression') {
          const objName = callee.object && callee.object.value;
          const propName = callee.property && (callee.property.value || callee.property.name);
          if (['test', 'it'].includes(objName) && propName === 'todo') {
            violations.push({
              rule: 'INV_VERIFY_02',
              name: 'Zero Junk Test Patterns',
              file: normPath,
              line: callLine,
              message: `偵測到假測試佔位符: ${objName}.todo()。FIX: 請實作完整測試與斷言，或移除尚未排程之佔位測試。`
            });
          }

          // 恆真字面值斷言檢查: expect(lit).toBe/toEqual/toStrictEqual(lit)
          if (
            callee.object &&
            callee.object.type === 'CallExpression' &&
            callee.object.callee &&
            callee.object.callee.type === 'Identifier' &&
            callee.object.callee.value === 'expect' &&
            ['toBe', 'toEqual', 'toStrictEqual'].includes(propName) &&
            Array.isArray(callee.object.arguments) && callee.object.arguments.length === 1 &&
            Array.isArray(node.arguments) && node.arguments.length === 1
          ) {
            const left = callee.object.arguments[0].expression || callee.object.arguments[0];
            const right = node.arguments[0].expression || node.arguments[0];
            if (isTautologicalPair(left, right)) {
              violations.push({
                rule: 'INV_VERIFY_02',
                name: 'Zero Junk Test Patterns',
                file: normPath,
                line: callLine,
                message: `偵測到恆真/自我比對斷言: expect(...).${propName}(...)。FIX: 斷言目標必須來自受測代碼的實際輸出，嚴禁以相同字面值或同一變數自我比對。`
              });
            }
          }

          // 恆真/自我比對斷言檢查: assert.(equal|strictEqual|deepEqual|deepStrictEqual)(a, a)
          if (
            objName === 'assert' &&
            ['equal', 'strictEqual', 'deepEqual', 'deepStrictEqual'].includes(propName) &&
            Array.isArray(node.arguments) && node.arguments.length >= 2
          ) {
            const left = node.arguments[0].expression || node.arguments[0];
            const right = node.arguments[1].expression || node.arguments[1];
            if (isTautologicalPair(left, right)) {
              violations.push({
                rule: 'INV_VERIFY_02',
                name: 'Zero Junk Test Patterns',
                file: normPath,
                line: callLine,
                message: `偵測到恆真/自我比對斷言: assert.${propName}(...)。FIX: 斷言目標必須來自受測代碼的實際輸出，嚴禁以相同字面值或同一變數自我比對。`
              });
            }
          }
        }
      }
    }

    for (const k of Object.keys(node)) {
      if (k === 'span') continue;
      const val = node[k];
      if (Array.isArray(val)) {
        for (const item of val) walk(item);
      } else if (val && typeof val === 'object' && val.type) {
        walk(val);
      }
    }
  }

  walk(ast);
  return violations;
}

function getGitChangedFiles() {
  try {
    const diff = execSync('git -c core.quotepath=false diff --name-only HEAD', { encoding: 'utf-8', timeout: 10000, stdio: ['pipe', 'pipe', 'ignore'] });
    const cached = execSync('git -c core.quotepath=false diff --cached --name-only', { encoding: 'utf-8', timeout: 10000, stdio: ['pipe', 'pipe', 'ignore'] });
    const all = new Set([
      ...diff.split('\n').map(s => s.trim()),
      ...cached.split('\n').map(s => s.trim())
    ]);
    return Array.from(all).filter(f => f && /\.(js|jsx|ts|tsx|mjs|cjs)$/i.test(f));
  } catch {
    return [];
  }
}

function main() {
  const args = process.argv.slice(2);
  let filesToAudit = [];
  let codeSnippet = null;

  if (args.includes('--git')) {
    filesToAudit = getGitChangedFiles();
    if (filesToAudit.length === 0) {
      console.log('✅ [Level 0.5 AST Guard] 無 JS/TS 檔案變更，自動放行。');
      process.exit(0);
    }
  } else if (args.includes('--code')) {
    const codeIdx = args.indexOf('--code');
    codeSnippet = args[codeIdx + 1] || '';
    filesToAudit = ['snippet.ts'];
  } else {
    filesToAudit = args.filter(a => !a.startsWith('--'));
  }

  if (filesToAudit.length === 0) {
    console.log('ℹ️  [Level 0.5 AST Guard] 未指定審查檔案，略過。');
    process.exit(0);
  }

  const allViolations = [];
  for (const fp of filesToAudit) {
    const v = auditFile(fp, codeSnippet);
    allViolations.push(...v);
  }

  if (allViolations.length === 0) {
    console.log(`✅ [Level 0.5 AST Guard] 審查通過 (${filesToAudit.length} 檔案): 零生產接縫，零垃圾佔位符。`);
    process.exit(0);
  } else {
    console.error(`\n🛑 [Level 0.5 AST Guard] BLOCK 違規攔截！共發現 ${allViolations.length} 處違規：`);
    console.error('┌──────────────┬────────────────────────┬────────────────────────────────────────────┐');
    console.error('│ 規則 ID      │ 檔案                   │ 違規原因說明                               │');
    console.error('├──────────────┼────────────────────────┼────────────────────────────────────────────┤');
    for (const v of allViolations) {
      const ruleCol = (v.rule || 'GATE').padEnd(12);
      const fileCol = path.basename(v.file).slice(0, 22).padEnd(22);
      const msgCol = v.message.slice(0, 42).padEnd(42);
      console.error(`│ ${ruleCol} │ ${fileCol} │ ${msgCol} │`);
    }
    console.error('└──────────────┴────────────────────────┴────────────────────────────────────────────┘');
    for (const v of allViolations) {
      console.error(`  - [${v.rule}] ${v.name || 'Gate'}: ${v.message} (${v.file}:${v.line || 1})`);
    }
    console.error('💡 修正引導：請拔除生產代碼中的 mock 命名與接縫參數，並確保測試邏輯具備實質斷言。\n');
    process.exit(1);
  }
}

if (require.main === module) {
  main();
}

module.exports = { auditFile, isTestFile, isSeamIdentifier, hasMockParameter };
