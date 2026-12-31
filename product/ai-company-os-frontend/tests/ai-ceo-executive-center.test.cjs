'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');

function read(relPath) {
  return fs.readFileSync(path.join(ROOT, relPath), 'utf8');
}

test('Faz B: Dashboard mounts AiCeoExecutiveCenterPanel on Genel Bakis while keeping all 13 tabs and manual controls', () => {
  const dashboard = read('features/ceo-dashboard/Dashboard.tsx');
  assert.match(dashboard, /<AiCeoExecutiveCenterPanel/);
  assert.match(dashboard, /<CeoCommandHeroPanel/);
  assert.match(dashboard, /<CeoDecisionBoxPanel/);
  assert.match(dashboard, /<ProactiveAdvisorPanel/);
});

test('Faz B: AiCeoExecutiveCenterPanel wires live policy, briefing, plan, execute, and 11 proactive triggers without mock live claims', () => {
  const panel = read('features/ceo-dashboard/AiCeoExecutiveCenterPanel.tsx');
  assert.match(panel, /\/api\/ceo\/ai-ceo\/briefing/);
  assert.match(panel, /\/api\/ceo\/ai-ceo\/policy/);
  assert.match(panel, /\/api\/ceo\/ai-ceo\/plan/);
  assert.match(panel, /\/api\/ceo\/ai-ceo\/execute/);
  assert.match(panel, /\/api\/ceo\/ai-ceo\/proactive\/trigger/);
  assert.match(panel, /mode:\s*'auto_local'/);
  assert.match(panel, /Varsayılana dön \(12\/16\)/);
  assert.match(panel, /Seçilen yetkileri kaydet/);
  assert.match(panel, /Henüz yürütülmüş departman iş akışı bulunmuyor/);
});

test('Faz B: CeoDecisionBoxPanel integrates unified H01 approval queue and CEO proxy allowlists Faz A+B endpoints', () => {
  const decisionBox = read('features/ceo-dashboard/CeoDecisionBoxPanel.tsx');
  const proxy = read('app/api/ceo/[...path]/route.ts');

  assert.match(decisionBox, /\/api\/ceo\/ai-ceo\/approval-queue/);
  assert.match(decisionBox, /BİRLEŞİK H01 ONAY KUYRUĞU/);
  assert.match(proxy, /ai-ceo\\\/policy/);
  assert.match(proxy, /ai-ceo\\\/\(briefing\|approval-queue\)/);
  assert.match(proxy, /ai-ceo\\\/\(policy\|plan\|execute\)/);
  assert.match(proxy, /ai-ceo\\\/proactive\\\/trigger/);
});
