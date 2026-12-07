const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const page = readFileSync(path.resolve(__dirname, '../../www/stock_entry.html'), 'utf8');
const handlerStart = page.indexOf('async function saveIssue()');
const handler = page.slice(handlerStart, page.indexOf("    document.addEventListener('DOMContentLoaded'", handlerStart));
const issueEndpoint = '/api/method/dana_erp.stock.create_material_issue';

async function saveIssue(rows) {
  const requests = [];
  const messageClasses = new Set(['hidden']);
  const message = {
    textContent: '',
    classList: { add: value => messageClasses.add(value), remove: value => messageClasses.delete(value) },
    dataset: {
      missingSource: page.match(/data-missing-source="{{ _\('([^']+)'\) \| e }}"/)?.[1],
    },
  };
  const fields = new Map([
    ['issue-message', message],
    ['save-issue-spinner', { classList: { add() {}, remove() {} } }],
    ['save-issue-btn', { disabled: false }],
    ['save-issue-text', { textContent: '' }],
  ]);
  const tbody = {
    querySelectorAll: () => rows.map(([batch, warehouse]) => {
      const values = { '.batch-no': batch, '.item-code': 'ITEM', '.qty': '1', '.s-warehouse': warehouse };
      return { querySelector: selector => ({ value: values[selector] }) };
    }),
  };
  const context = {
    FormData,
    console: { error: assert.fail },
    document: {
      querySelector: () => ({ querySelector: () => tbody }),
      querySelectorAll: () => [{ click() {} }],
      getElementById: id => fields.get(id),
    },
    frappe: { csrf_token: 'test' },
    fetch: async (url, options) => {
      requests.push({ url, method: options.method, payload: JSON.parse(options.body.get('data')) });
      return { json: async () => ({ message: { status: 'success', message: { name: 'MAT-STE-1' } } }) };
    },
  };
  runInNewContext(handler, context);
  await context.saveIssue();
  return { requests, text: message.textContent, hidden: messageClasses.has('hidden') };
}

test('a depleted batch alone identifies the batch and blocks the issue POST', async () => {
  const result = await saveIssue([['DEPLETED-1', '']]);

  assert.equal(result.requests.length, 0, 'No issue POST should be sent for a depleted batch');
  assert.match(result.text, /No source warehouse.*DEPLETED-1/);
  assert.equal(result.hidden, false);
});

test('a depleted batch after a stocked batch cannot use the header warehouse', async () => {
  const result = await saveIssue([['STOCKED-1', 'Stores A'], ['DEPLETED-2', '']]);

  assert.equal(result.requests.length, 0, 'No issue POST should be sent when the second row has no source');
  assert.match(result.text, /No source warehouse.*DEPLETED-2/);
  assert.equal(result.hidden, false);
});

test('a valid multi-row issue sends each batch with its own source warehouse', async () => {
  const result = await saveIssue([['STOCKED-1', 'Stores A'], ['STOCKED-2', 'Stores B']]);

  assert.equal(result.requests.length, 1);
  const [request] = result.requests;
  assert.equal(request.url, issueEndpoint);
  assert.equal(request.method, 'POST');
  assert.deepEqual(request.payload.items.map(item => [item.batch_no, item.s_warehouse]), [
    ['STOCKED-1', 'Stores A'],
    ['STOCKED-2', 'Stores B'],
  ]);
});
