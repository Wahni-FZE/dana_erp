const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const page = readFileSync(path.resolve(__dirname, '../../www/stock_entry.html'), 'utf8');
const start = page.indexOf('async function saveReceipt()');
const handler = page.slice(start, page.indexOf('async function saveIssue()', start));
const note = 'Keep this receipt comment';

async function saveReceipt(response) {
  const comments = { value: note };
  const batch = 'BATCH-42';
  const rowFields = {
    '.batch-no': { value: batch, dataset: { resolvedBatch: batch } },
    '.item-code': { value: 'ITEM-42' },
    '.warehouse': { value: 'Stores - DC' },
    '.qty': { value: '1' },
  };
  const row = { querySelector: selector => rowFields[selector] };
  const tbody = { querySelectorAll: () => [row] };
  const error = { classList: { add() {}, remove() {} } };
  const fields = {
    receiptForm: { querySelector: () => tbody },
    receipt_comments: comments,
    receiptModalError: error,
    machine_name: { value: '' },
    operator_name: { value: '' },
    'save-receipt-btn': {},
    'save-receipt-text': {},
    'save-receipt-spinner': { classList: { add() {}, remove() {} } },
  };
  let closed = false;
  let requested = false;
  const context = {
    FormData,
    receipt_comments: comments,
    document: {
      getElementById: id => fields[id],
      querySelectorAll: () => [{ click() {} }],
    },
    frappe: { csrf_token: 'test' },
    fetch: async () => {
      requested = true;
      return { json: async () => ({ message: response }) };
    },
    alert() {},
    hideModal() { closed = true; },
    console: { error() {} },
  };

  runInNewContext(handler, context);
  await context.saveReceipt();
  assert.ok(requested, 'the receipt form reached the save endpoint');
  return { comment: comments.value, closed, error: error.textContent };
}

test('a successful receipt save clears Comments for the next receipt', async () => {
  const result = await saveReceipt({ status: 'success', message: { name: 'MAT-STE-00042' } });

  assert.equal(result.closed, true);
  assert.equal(result.comment, '');
});

test('a rejected receipt save keeps the form open with the typed Comments', async () => {
  const result = await saveReceipt({ status: 'error', message: 'Stock Entry was rejected' });

  assert.equal(result.closed, false);
  assert.equal(result.error, 'Error: Stock Entry was rejected');
  assert.equal(result.comment, note);
});
