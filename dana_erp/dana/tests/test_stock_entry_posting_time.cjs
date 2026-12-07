const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

process.env.TZ = 'Asia/Kolkata';

const page = readFileSync(path.resolve(__dirname, '../../www/stock_entry.html'), 'utf8');
const start = page.indexOf('async function saveReceipt()');
const handlers = page.slice(start, page.indexOf("    document.addEventListener('DOMContentLoaded'", start));

async function getPostingFields(handler, instant, clockStep) {
  let now = Date.parse(instant);
  class BrowserDate extends Date {
    constructor() {
      super(now);
      now += clockStep;
    }
  }

  const fields = {
    '.batch-no': { value: 'BATCH-42', dataset: { resolvedBatch: 'BATCH-42' } },
    '.item-code': { value: 'ITEM-42' },
    '.warehouse': { value: 'Stores - DC' },
    '.s-warehouse': { value: 'Stores - DC' },
    '.qty': { value: '1' },
  };
  const row = { querySelector: selector => fields[selector] };
  const form = { querySelector: () => ({ querySelectorAll: () => [row] }) };
  const elements = new Map([['receiptForm', form]]);
  let payload;
  const context = {
    Date: BrowserDate,
    FormData,
    console: { error: assert.fail },
    document: {
      querySelector: () => form,
      querySelectorAll: () => [{ click() {} }],
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, { value: '', classList: { add() {}, remove() {} } });
        return elements.get(id);
      },
    },
    alert() {},
    hideModal() {},
    window: {},
    frappe: { csrf_token: 'test' },
    receipt_comments: { value: '' },
    fetch: async (_url, { body }) => {
      payload = JSON.parse(body.get('data'));
      return { json: async () => ({ message: { status: 'success', message: { name: 'STE-42' } } }) };
    },
  };
  runInNewContext(handlers, context);
  await context[handler]();
  assert.ok(payload, 'the form sent a save request');
  return [payload.posting_date, payload.posting_time];
}

const cases = [
  { name: 'after local midnight', instant: '2026-03-31T20:00:00Z', expected: ['2026-04-01', '01:30:00'] },
  {
    name: 'before local midnight when the next clock read would cross midnight',
    instant: '2026-03-31T18:29:59Z',
    clockStep: 1000,
    expected: ['2026-03-31', '23:59:59'],
  },
  { name: 'during local daytime', instant: '2026-04-01T07:04:05Z', expected: ['2026-04-01', '12:34:05'] },
];

for (const handler of ['saveReceipt', 'saveIssue']) {
  for (const { name, instant, clockStep = 0, expected } of cases) {
    test(`${handler} sends local posting fields ${name}`, async () => {
      assert.deepEqual(await getPostingFields(handler, instant, clockStep), expected);
    });
  }
}
