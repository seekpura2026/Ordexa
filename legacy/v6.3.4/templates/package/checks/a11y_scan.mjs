#!/usr/bin/env node
// Run a native axe-core scan in the package browser (Node/Playwright entry).
//
// The engine is the package's pinned, integrity-checked axe.min.js; the result
// written to --out is the engine's complete ``axe.run`` object. Projects that
// use ``@axe-core/playwright`` may instead hand ``AxeBuilder.analyze()``'s result
// to the gate, provided it carries the same native fields.
//
// Exit codes: 0 scanned; 2 environment missing; 3 engine integrity; 4 scan error.

import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync, mkdirSync, existsSync, renameSync, readdirSync, statSync } from 'node:fs';
import { dirname, isAbsolute, relative, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const DEFAULT_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const BROWSERS = ['/usr/bin/chromium', '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable', '/usr/bin/chromium-browser'];

function fail(code, kind, detail) {
  process.stdout.write(JSON.stringify({ result: kind, detail }) + '\n');
  process.exit(code);
}

function args() {
  const out = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 1) {
    const key = argv[i];
    if (!key.startsWith('--')) continue;
    const name = key.slice(2);
    const value = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : 'true';
    out[name] = value;
  }
  return out;
}

function engineLock(path) {
  if (!existsSync(path)) throw new Error(`engine file missing: ${path}`);
  const data = readFileSync(path);
  const digest = createHash('sha256').update(data).digest('hex');
  const sumsPath = resolve(dirname(path), 'SHA256SUMS');
  if (!existsSync(sumsPath)) throw new Error(`engine SHA256SUMS missing beside ${path}`);
  const approved = {};
  for (const line of readFileSync(sumsPath, 'utf8').split('\n')) {
    const parts = line.trim().split(/\s+/);
    if (parts.length === 2) approved[parts[1]] = parts[0].toLowerCase();
  }
  const name = path.split('/').pop();
  if (approved[name] !== digest) {
    throw new Error(`engine integrity mismatch for ${name}: ${digest} is not in SHA256SUMS`);
  }
  let version = '';
  const versionPath = resolve(dirname(path), 'VERSION');
  if (existsSync(versionPath)) {
    const match = readFileSync(versionPath, 'utf8').match(/\b(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)\b/);
    version = match ? match[1] : '';
  }
  return { source: data.toString('utf8'), digest, version };
}

function viewport(text) {
  const match = String(text || '').match(/^\s*(\d{2,5})\s*[xX]\s*(\d{2,5})\s*$/);
  if (!match) throw new Error(`viewport must be WIDTHxHEIGHT, got ${text}`);
  return { width: Number(match[1]), height: Number(match[2]) };
}

function detectCandidate(root) {
  const dir = resolve(root, 'state/TASK_RUNS');
  if (!existsSync(dir)) return '';
  const rows = readdirSync(dir)
    .filter((name) => name.endsWith('.json'))
    .map((name) => {
      const path = resolve(dir, name);
      return { path, mtime: statSync(path).mtimeMs };
    })
    .sort((a, b) => b.mtime - a.mtime);
  try {
    const state = JSON.parse(readFileSync(resolve(root, 'state/STATE.json'), 'utf8'));
    const current = state && typeof state.current === 'object' ? state.current : {};
    const taskId = String(state.current_task || current.task_id || '');
    if (taskId) rows.unshift({ path: resolve(dir, `${taskId}.json`), mtime: Infinity });
  } catch {
    // no state record: use the newest run below
  }
  for (const row of rows) {
    try {
      const doc = JSON.parse(readFileSync(row.path, 'utf8'));
      const candidate = doc.candidate && typeof doc.candidate === 'object' ? doc.candidate : {};
      const digest = candidate.digest || doc.candidate_digest || '';
      if (digest) return String(digest);
    } catch {
      // unreadable run record: keep looking
    }
  }
  return '';
}

function writeJson(path, doc) {
  mkdirSync(dirname(path), { recursive: true });
  const tmp = `${path}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify(doc, null, 2) + '\n', 'utf8');
  renameSync(tmp, path);
}

async function main() {
  const a = args();
  if (!a.out) fail(4, 'SCAN_INPUT_INVALID', '--out is required');
  if (!a.url && !a.page) fail(4, 'SCAN_INPUT_INVALID', 'one of --url/--page is required');
  const root = process.cwd();
  const candidate = String(a.candidate || '').trim() || detectCandidate(root);
  let size;
  try {
    size = viewport(a.viewport || '1024x768');
  } catch (error) {
    fail(4, 'SCAN_INPUT_INVALID', error.message);
  }
  const tags = (a.tags || DEFAULT_TAGS.join(',')).split(',').map((x) => x.trim()).filter(Boolean);
  if (!tags.length) fail(4, 'SCAN_INPUT_INVALID', 'no axe tags requested');
  const enginePath = resolve(root, a.engine || 'vendor/axe-core/axe.min.js');
  let engine;
  try {
    engine = engineLock(enginePath);
  } catch (error) {
    fail(3, 'ENGINE_INTEGRITY_ERROR', error.message);
  }
  let playwright;
  try {
    playwright = await import('playwright');
  } catch {
    fail(2, 'ENVIRONMENT_MISSING', 'node playwright is not installed in this package');
  }
  const executable = a.browser || BROWSERS.find((x) => existsSync(x));
  if (!executable || !existsSync(executable)) {
    fail(2, 'ENVIRONMENT_MISSING', 'no Chromium executable found; pass --browser');
  }
  const target = a.page ? pathToFileURL(resolve(root, a.page)).href : a.url;
  let result;
  let actualUrl;
  let axeVersion;
  let stateObserved = true;
  let stateEvidence = 'page-load';
  try {
    const browser = await playwright.chromium.launch({ headless: true, executablePath: executable });
    try {
      const page = await browser.newPage({ viewport: size });
      page.setDefaultTimeout(120000);
      await page.goto(target, { waitUntil: 'load' });
      if (a['setup-js']) await page.evaluate(a['setup-js']);
      if (a['ready-selector']) {
        await page.locator(a['ready-selector']).first().waitFor({
          state: 'visible', timeout: Number(a['ready-timeout'] || 20000),
        });
        stateEvidence = `selector:${a['ready-selector']}`;
      } else if (a['state-probe-js']) {
        const ok = await page.evaluate(`(() => Boolean(${a['state-probe-js']}))()`);
        if (!ok) fail(4, 'STATE_OBSERVATION_FAILED', 'state probe is false');
        stateEvidence = `probe:${a['state-probe-js']}`;
      } else if ((a.state || 'default') !== 'default') {
        fail(4, 'STATE_OBSERVATION_REQUIRED',
          'a non-default --state needs --ready-selector or --state-probe-js');
      }
      await page.addScriptTag({ content: engine.source });
      axeVersion = String(await page.evaluate(() => window.axe.version));
      result = await page.evaluate((values) => window.axe.run(document, {
        runOnly: { type: 'tag', values },
      }), tags);
      actualUrl = page.url();
    } finally {
      await browser.close();
    }
  } catch (error) {
    fail(4, 'SCAN_ERROR', `${error && error.message ? error.message : error}`);
  }
  if (!result || typeof result !== 'object') fail(4, 'SCAN_ERROR', 'axe.run did not return an object');
  if (engine.version && axeVersion !== engine.version) {
    fail(3, 'ENGINE_INTEGRITY_ERROR',
      `loaded axe version ${axeVersion} != pinned ${engine.version}`);
  }
  const testEngine = result.testEngine && typeof result.testEngine === 'object' ? result.testEngine : {};
  Object.assign(result, {
    url: actualUrl,
    viewport: `${size.width}x${size.height}`,
    browser: executable ? executable.split('/').pop() : '',
    state: a.state || 'default',
    stateObserved,
    stateEvidence,
    runTags: tags,
    pageId: a['page-id'] || null,
    caseId: a['case-id'] || null,
    actor: a.actor || null,
    candidate: candidate || null,
    engine: {
      name: testEngine.name || 'axe-core',
      version: axeVersion,
      path: isAbsolute(enginePath) && enginePath.startsWith(root)
        ? relative(root, enginePath) : enginePath,
      sha256: `sha256:${engine.digest}`,
    },
    adapter: {
      path: isAbsolute(process.argv[1] || '') && resolve(process.argv[1]).startsWith(root)
        ? relative(root, resolve(process.argv[1])) : (process.argv[1] || ''),
      sha256: `sha256:${createHash('sha256').update(readFileSync(resolve(process.argv[1]))).digest('hex')}`,
    },
    capturedAt: new Date().toISOString(),
  });
  try {
    writeJson(resolve(root, a.out), result);
  } catch (error) {
    fail(4, 'SCAN_OUTPUT_ERROR', error.message);
  }
  process.stdout.write(JSON.stringify({
    result: 'SCANNED',
    out: a.out,
    engine: result.engine,
    url: result.url,
    viewport: result.viewport,
    state: result.state,
    violations: (result.violations || []).length,
    incomplete: (result.incomplete || []).length,
    passes: (result.passes || []).length,
  }) + '\n');
}

main().catch((error) => fail(4, 'SCAN_ERROR', error && error.message ? error.message : String(error)));
