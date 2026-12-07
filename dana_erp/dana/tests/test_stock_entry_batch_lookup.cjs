const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const appRoot = path.resolve(__dirname, '../..');
const script = readFileSync(path.join(appRoot, 'public/js/stock.js'), 'utf8');
const page = readFileSync(path.join(appRoot, 'www/stock_entry.html'), 'utf8');
const handlers = page.slice(
  page.indexOf('async function fetchReceiptBatchData('),
  page.indexOf('document.addEventListener(\'DOMContentLoaded\'', page.indexOf('async function saveIssue(')),
);

class Field extends EventTarget {
  classList = new Set(['hidden']);
  className = '';
  dataset = {};
  disabled = false;
  tagName = 'INPUT';
  textContent = '';
  #value = '';
  selectedOptions = [];

  constructor() {
    super();
    this.classList.remove = this.classList.delete;
  }

  get value() {
    return this.#value;
  }

  set value(value) {
    this.#value = String(value);
  }

  set innerHTML(html) {
    const firstOption = html.match(/<option value="([^"]+)"(?: data-qty="([^"]+)")?>/);
    this.value = firstOption?.[1] || '';
    this.selectedOptions = firstOption ? [{ dataset: { qty: firstOption[2] } }] : [];
  }

  focus() {}
}

function setup(formType) {
  const issue = formType === 'issue';
  const warehouseClass = issue ? '.s-warehouse' : '.warehouse';
  const fields = new Map();
  for (const selector of ['.batch-no', '.item-code', '.qty', '.available-qty', warehouseClass]) {
    fields.set(selector, new Field());
  }

  const error = new Field();
  const issueModal = new Field();
  const row = { querySelector: selector => fields.get(selector), closest: () => form };
  const tbody = { querySelectorAll: () => [row] };
  const form = {
    querySelector: selector => selector === 'tbody' ? tbody : error,
  };
  const batch = fields.get('.batch-no');
  batch.closest = () => row;
  batch.matches = selector => selector === '.batch-no';
  fields.get('.qty').value = '1';
  const ids = new Map([
    ['issueModal', issueModal], ['issue-message', error], ['receiptModalError', error],
  ]);
  const posts = [];
  let nextLookup;

  function bindWarehouse(field) {
    field.replaceWith = replacement => fields.set(warehouseClass, replacement);
    return field;
  }

  bindWarehouse(fields.get(warehouseClass));
  const context = {
    Event,
    FormData,
    console: { error() {} },
    frappe: { csrf_token: 'test' },
    document: {
      addEventListener() {},
      createElement(tag) {
        const field = bindWarehouse(new Field());
        field.tagName = tag.toUpperCase();
        return field;
      },
      getElementById(id) {
        if (!ids.has(id)) ids.set(id, new Field());
        return ids.get(id);
      },
      querySelector: () => form,
    },
    async fetch(url, options) {
      if (options.method === 'POST') {
        posts.push(url);
        return response('null');
      }
      return nextLookup();
    },
  };

  runInNewContext(script + '\n' + handlers, context);

  return {
    batch,
    error,
    posts,
    edit(name) {
      batch.value = name;
      if (issue) {
        const event = new Event('input');
        Object.defineProperty(event, 'target', { value: batch });
        issueModal.dispatchEvent(event);
      } else {
        context.clearReceiptBatchData(batch);
      }
    },
    lookup(reply) {
      nextLookup = reply;
      return issue ? context.fetchIssueBatchData(batch) : context.fetchReceiptBatchData(batch);
    },
    save: () => context.saveIssue(),
    warehouse: () => fields.get(warehouseClass),
    details: () => [
      fields.get('.item-code').value,
      fields.get(warehouseClass).value,
      String(fields.get('.available-qty').value),
    ],
  };
}

function response(body, status = 200) {
  return new Response(body, { status });
}

function validReply(itemCode, warehouse, qty, status) {
  return response(JSON.stringify({ message: {
    status: 'success',
    message: { item_code: itemCode, batch_qty: qty, warehouses: [{ warehouse, available_qty: qty }] },
  } }), status);
}

test('changing the issue batch clears the old stock immediately and blocks save during lookup', async () => {
  const issue = setup('issue');
  issue.edit('BATCH-1');
  await issue.lookup(() => validReply('ITEM-1', 'Stock - RC', 7));
  assert.deepEqual(issue.details(), ['ITEM-1', 'Stock - RC', '7']);

  issue.edit('BATCH-2');
  const beforeBlur = issue.details();
  let completeLookup;
  const pending = new Promise(resolve => { completeLookup = resolve; });
  const lookup = issue.lookup(() => pending);
  const duringLookup = issue.details();
  const batchWasDisabled = issue.batch.disabled;
  await issue.save();
  completeLookup(validReply('ITEM-2', 'Reserve - RC', 3));
  await lookup;

  assert.deepEqual({ beforeBlur, duringLookup, posts: issue.posts }, {
    beforeBlur: ['', '', ''], duringLookup: ['', '', ''], posts: [],
  });
  assert.equal(batchWasDisabled, true);
  assert.deepEqual(issue.details(), ['ITEM-2', 'Reserve - RC', '3']);
});

const failures = [
  ['rejected fetch', async () => { throw new Error('Network error'); }, 'Error fetching batch details'],
  ['non-JSON response', () => response('<h1>Unavailable</h1>'), 'Error fetching batch details'],
  ['HTTP 503 with a success body', () => validReply('WRONG-ITEM', 'Wrong - RC', 9, 503), 'Error fetching batch details'],
  ['malformed stock details', () => response(JSON.stringify({ message: {
    status: 'success', message: { item_code: 'WRONG-ITEM', batch_qty: 9, warehouses: 'invalid' },
  } })), 'Invalid response from server'],
  ['malformed warehouse option', () => response(JSON.stringify({ message: {
    status: 'success', message: { item_code: 'WRONG-ITEM', batch_qty: 9, warehouses: [{}] },
  } })), 'Invalid response from server'],
  ['malformed fallback warehouse', () => response(JSON.stringify({ message: {
    status: 'success', message: { item_code: 'WRONG-ITEM', batch_qty: 0, warehouses: [], batch_warehouse: {} },
  } })), 'Invalid response from server'],
];

for (const formType of ['issue', 'receipt']) {
  for (const [label, reply, feedback] of failures) {
    test(`${formType} clears the warehouse choices on ${label} and can recover`, async () => {
      const form = setup(formType);
      form.edit('BATCH-1');
      await form.lookup(() => response(JSON.stringify({ message: {
        status: 'success',
        message: {
          item_code: 'ITEM-1', batch_qty: 8,
          warehouses: [{ warehouse: 'Stock - RC', available_qty: 7 }, { warehouse: 'Reserve - RC', available_qty: 1 }],
        },
      } })));
      const oldWarehouse = form.warehouse();
      assert.equal(oldWarehouse.tagName, 'SELECT');
      assert.deepEqual(form.details(), ['ITEM-1', 'Stock - RC', '7']);

      // A repeat lookup can fail after a valid result for the same batch.
      await form.lookup(reply);
      const failedLookup = {
        details: form.details(),
        warehouse: form.warehouse().tagName,
        batchDisabled: form.batch.disabled,
        message: form.error.textContent,
        hidden: form.error.classList.has('hidden'),
      };
      if (formType === 'issue') await form.save();
      assert.deepEqual({ ...failedLookup, posts: form.posts }, {
        details: ['', '', ''], warehouse: 'INPUT', batchDisabled: false, message: feedback, hidden: false, posts: [],
      });
      assert.notEqual(form.warehouse(), oldWarehouse);

      await form.lookup(() => validReply('ITEM-1', 'Stock - RC', 7));
      assert.deepEqual(form.details(), ['ITEM-1', 'Stock - RC', '7']);
      assert.equal(form.error.classList.has('hidden'), true);
    });
  }
}
