// node --test — the inline sprite in index.html must match the vendored Phosphor files in
// /app/icons (MASTER §4 Icon), and every <use> must point at a symbol that exists.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { test } from 'node:test';

const appDir = new URL('../', import.meta.url);
const index = readFileSync(new URL('index.html', appDir), 'utf8');
const iconDir = new URL('icons/', appDir);
const files = readdirSync(iconDir).filter((f) => f.endsWith('.svg'));

test('every vendored icon is in the sprite with identical path data', () => {
  assert.ok(files.length > 0);
  for (const f of files) {
    const name = f.slice(0, -4);
    const inner = readFileSync(new URL(f, iconDir), 'utf8').match(/<svg[^>]*>([\s\S]*)<\/svg>/)[1].trim();
    const symbol = index.match(new RegExp(`<symbol id="i-${name}" viewBox="0 0 256 256" fill="currentColor">([\\s\\S]*?)</symbol>`));
    assert.ok(symbol, `missing symbol i-${name}`);
    assert.equal(symbol[1], inner, `symbol i-${name} differs from icons/${f}`);
  }
});

test('the sprite has no extra symbols and every <use> resolves', () => {
  const symbols = [...index.matchAll(/<symbol id="i-([a-z-]+)"/g)].map((m) => m[1]).sort();
  assert.deepEqual(symbols, files.map((f) => f.slice(0, -4)).sort());
  for (const [, ref] of index.matchAll(/<use href="#i-([a-z-]+)"/g)) assert.ok(symbols.includes(ref), `#i-${ref}`);
});
