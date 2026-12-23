#!/bin/bash
# Can Vitest / Playwright / Next serve old code after a same-length rewrite?
# natural = rewritten at once, no pause; pinned = same mtime forced (cp -p, tar, a coarse filesystem).
cd /app; T='2026-01-01 00:00:00'
put() { printf '%s' "$2" > "$1"; [ "$3" = pinned ] && touch -d "$T" "$1"; true; }
unit() { pnpm exec vitest run tests/unit/c.test.ts >/tmp/o 2>&1; echo "exit $?"; }
pw() { pnpm exec playwright test tests/e2e/c.spec.ts --config /app/pw-c.config.ts >/tmp/o 2>&1; echo "exit $?"; }
cat > src/c.ts <<<''; cat > tests/unit/c.test.ts <<<"import {expect,test} from 'vitest'; import {f} from '../../src/c'; test('c',()=>{expect(f()).toBe(1)});"
cat > tests/e2e/c.spec.ts <<<"import {expect,test} from '@playwright/test'; import {f} from '../../src/c'; test('c',()=>{expect(f()).toBe(1)});"
echo "import { defineConfig } from '@playwright/test'; export default defineConfig({ testDir: 'tests/e2e' });" > pw-c.config.ts
for m in natural pinned; do for r in unit pw; do
 put src/c.ts 'export const f = () => 0;' $m; a=$($r); put src/c.ts 'export const f = () => 1;' $m; b=$($r); put src/c.ts 'export const f = () => 0;' $m; c=$($r)
 echo "$r $m: value0 -> $a (want 1) | value1 -> $b (want 0) | value0 -> $c (want 1)"; done; done
mkdir -p app/c; pg() { put src/v.ts "export const v = 'VERSION_$1';" $2; }
echo "import {v} from '../../src/v'; export default function P(){return <p>{v}</p>}" > app/c/page.tsx
for flag in "" "--turbopack"; do for m in natural pinned; do rm -rf .next
 pg A $m; pnpm exec next build $flag >/tmp/o 2>&1 || tail -5 /tmp/o; a=$(grep -o 'VERSION_[AB]' .next/server/app/c.html | sort -u | tr '\n' ' ')
 pg B $m; pnpm exec next build $flag >/tmp/o 2>&1 || tail -5 /tmp/o; b=$(grep -o 'VERSION_[AB]' .next/server/app/c.html | sort -u | tr '\n' ' ')
 echo "next build [${flag:-webpack}] $m: after A -> $a | after B -> $b (want VERSION_B)"; done; done
port=3200
for flag in "" "--turbopack"; do for m in natural pinned; do rm -rf .next; r=""
 for x in A B; do pg $x $m; port=$((port+1)); setsid pnpm exec next dev $flag -p $port >/tmp/o 2>&1 & 
  for i in $(seq 60); do sleep 0.5; h=$(curl -s -m 20 localhost:$port/c | grep -o 'VERSION_[AB]' | sort -u | tr '\n' ' '); [ -n "$h" ] && break; done; r="$r $x -> $h|"
  sleep 3; pkill -f 'next' ; sleep 1; done
 echo "next dev restart [${flag:-webpack}] $m:$r (want B)"; done; done
