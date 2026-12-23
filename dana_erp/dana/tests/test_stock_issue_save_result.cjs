const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const page = readFileSync(path.resolve(__dirname, '../../www/stock_entry.html'), 'utf8');
const handler = page.slice(
  page.indexOf('async function saveIssue()'),
  page.indexOf("    document.addEventListener('DOMContentLoaded'", page.indexOf('async function saveIssue()')),
);
const stockEntry = 'MAT-STE-2026-00042';
const success = { message: { status: 'success', message: { name: stockEntry } } };

async function saveIssue(response, { select2 = true } = {}) {
  const salesOrder = { value: 'SO-00042' };
  const message = { textContent: '', classList: new Set() };
  const fields = new Map([
    ['issue-sales-order', salesOrder],
    ['issue-message', message],
    ['save-issue-spinner', { classList: new Set() }],
    ['save-issue-btn', { disabled: false }],
    ['save-issue-text', { textContent: '' }],
  ]);
  const row = {
    querySelector: selector => ({ value: {
      '.batch-no': 'BATCH-42', '.item-code': 'ITEM-42', '.qty': '1', '.s-warehouse': 'Stores - DC',
    }[selector] }),
  };
  const tbody = { querySelectorAll: () => [row] };
  const notifications = [];
  function jQuery(element) {
    assert.equal(element, salesOrder);
    return { trigger: event => notifications.push({ event, value: element.value }) };
  }
  jQuery.fn = { select2() {} };
  const context = {
    FormData,
    console: { error: assert.fail },
    document: {
      querySelector: () => ({ querySelector: () => tbody }),
      querySelectorAll: () => [{ click() {} }],
      getElementById: id => fields.get(id),
    },
    window: select2 ? { jQuery } : {},
    frappe: { csrf_token: 'test' },
    fetch: async () => ({ json: async () => response }),
  };
  message.classList.remove = message.classList.delete;
  const spinnerClasses = fields.get('save-issue-spinner').classList;
  spinnerClasses.remove = spinnerClasses.delete;
  runInNewContext(handler, context);
  await context.saveIssue();
  return { message: message.textContent, value: salesOrder.value, notifications };
}

test('issue success displays the submitted Stock Entry from the Frappe response', async () => {
  const result = await saveIssue(success);

  assert.equal(result.message, 'Material Issued Successfully: MAT-STE-2026-00042');
});

test('issue success clears Sales Order before notifying Select2', async () => {
  const result = await saveIssue(success);

  assert.equal(result.value, '');
  assert.deepEqual(result.notifications, [{ event: 'change.select2', value: '' }]);
});

test('issue success clears the native Sales Order when Select2 is unavailable', async () => {
  const result = await saveIssue(success, { select2: false });

  assert.equal(result.value, '');
});

test('a failed issue save keeps the selected Sales Order and shows the error', async () => {
  const result = await saveIssue({ message: { status: 'error', message: 'Insufficient stock' } });

  assert.equal(result.message, 'Error creating issue: Insufficient stock');
  assert.equal(result.value, 'SO-00042');
  assert.deepEqual(result.notifications, []);
});

test('the issue preview follows the selected order and ignores stale replies', async () => {
  const start = page.indexOf('async function showSalesPerson()');
  const lookup = page.slice(start, page.indexOf('if (window.jQuery', start));
  const salesOrderSelect = { value: 'SO-1' };
  const salesPerson = { value: '' };
  const requests = [];
  const context = {
    salesOrderSelect, salesPerson, URLSearchParams,
    fetch: url => new Promise(resolve => {
      const params = new URL(url, 'https://example.invalid').searchParams;
      assert.equal(params.get('sales_order'), salesOrderSelect.value);
      assert.equal(params.get('include_sales_team'), '0');
      requests.push(message => resolve({ ok: true, json: async () => ({ message }) }));
    }),
  };
  runInNewContext(lookup, context);
  const first = context.showSalesPerson();
  salesOrderSelect.value = 'SO-2';
  const second = context.showSalesPerson();
  requests[1]('Second');
  await second;
  requests[0]('First');
  await first;
  assert.equal(salesPerson.value, 'Second');
  salesOrderSelect.value = '';
  await context.showSalesPerson();
  assert.equal(salesPerson.value, '');
  assert.equal(requests.length, 2);
});
