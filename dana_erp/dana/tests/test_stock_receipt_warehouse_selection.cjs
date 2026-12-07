const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const appRoot = path.resolve(__dirname, '../..');
const page = readFileSync(path.join(appRoot, 'www/stock_entry.html'), 'utf8');
const stockScript = readFileSync(path.join(appRoot, 'public/js/stock.js'), 'utf8');
const pageHandlers = page.slice(
  page.indexOf('async function fetchReceiptBatchData('),
  page.indexOf('async function saveIssue('),
);
const receiptRow = page.slice(
  page.indexOf('function createReceiptRowHTML('),
  page.indexOf('function createIssueRowHTML('),
);
const batchInputHandler = receiptRow.match(/oninput="([^"]+)"/)?.[1] || '';

class Field extends EventTarget {
  classList = { add() {}, remove() {} };
  className = '';
  dataset = {};
  value = '';
  tagName = 'INPUT';
  readOnly = false;
  options = [];

  focus() {}

  add(option) {
    if (!this.options.length) this.value = option.value;
    this.options.push(option);
  }

  get selectedOptions() {
    return this.options.filter(option => option.value === this.value);
  }
}

function setup(details, { issue = false, error = false } = {}) {
  const fields = new Map();
  const warehouseClass = issue ? '.s-warehouse' : '.warehouse';
  for (const selector of ['.batch-no', '.item-code', '.qty', '.available-qty', warehouseClass]) {
    fields.set(selector, new Field());
  }

  const batch = fields.get('.batch-no');
  batch.value = 'BATCH-1';
  fields.get('.qty').value = '1';
  const initialWarehouse = fields.get(warehouseClass);
  initialWarehouse.readOnly = true;

  const feedback = new Field();
  const tbody = { querySelectorAll: () => [row] };
  const form = {
    dataset: { warehousePlaceholder: 'Select Warehouse' },
    querySelector: selector => selector === 'tbody' ? tbody : feedback,
  };
  const row = { querySelector: selector => fields.get(selector), closest: () => form };
  batch.closest = () => row;

  const ids = new Map([['receiptForm', form], ['receiptModalError', feedback]]);
  const lookups = [];
  const posts = [];
  const context = {
    Event,
    FormData,
    Option: class Option {
      constructor(text, value) {
        this.text = text;
        this.value = value;
      }
    },
    frappe: { csrf_token: 'test' },
    receipt_comments: new Field(),
    alert() {},
    hideModal() {},
    console: { error: assert.fail },
    document: {
      addEventListener() {},
      createElement(tag) {
        const control = new Field();
        control.tagName = tag.toUpperCase();
        control.replaceWith = replacement => fields.set(warehouseClass, replacement);
        return control;
      },
      getElementById(id) {
        if (!ids.has(id)) ids.set(id, new Field());
        return ids.get(id);
      },
      querySelectorAll: () => [{ click() {} }],
    },
    async fetch(url, options) {
      if (options.method === 'POST') {
        posts.push(JSON.parse(options.body.get('data')));
        return { json: async () => ({ message: { status: 'success' } }) };
      }
      const request = new URL(url, 'http://localhost');
      lookups.push(request);
      const reply = error
        ? { status: 'error', message: 'Batch not found' }
        : {
            status: 'success',
            message: typeof details === 'function' ? await details(request.searchParams.get('batch_no')) : details,
          };
      return { json: async () => ({ message: reply }) };
    },
  };

  initialWarehouse.replaceWith = replacement => fields.set(warehouseClass, replacement);
  runInNewContext(stockScript + '\n' + pageHandlers, context);

  return {
    editBatch(value) {
      batch.value = value;
      runInNewContext(`(function () { ${batchInputHandler} }).call(batch)`, { ...context, batch });
    },
    lookup: () => issue ? context.fetchIssueBatchData(batch) : context.fetchReceiptBatchData(batch),
    save: () => context.saveReceipt(),
    warehouse: () => fields.get(warehouseClass),
    available: () => String(fields.get('.available-qty').value),
    feedback,
    lookups,
    posts,
  };
}

const noStock = { item_code: 'ITEM-1', batch_qty: 0, warehouses: [] };

test('a depleted receipt starts at zero and posts only the selected destination', async () => {
  const receipt = setup({ ...noStock, receipt_destinations: ['Reserve - RC', 'Stores & Shipping "A" - RC'] });

  await receipt.lookup();
  assert.equal(receipt.warehouse().tagName, 'SELECT', 'depleted receipt must offer a destination dropdown');
  assert.equal(receipt.lookups[0].searchParams.get('include_receipt_destinations'), '1');
  assert.equal(receipt.available(), '0');
  assert.deepEqual(receipt.warehouse().options.map(option => option.value), [
    '', 'Reserve - RC', 'Stores & Shipping "A" - RC',
  ]);
  await receipt.save();
  assert.equal(receipt.posts.length, 0);

  receipt.warehouse().value = 'Stores & Shipping "A" - RC';
  receipt.warehouse().dispatchEvent(new Event('change'));
  assert.equal(receipt.available(), '0');
  await receipt.save();

  assert.deepEqual(receipt.posts[0].items, [{
    batch_no: 'BATCH-1', item_code: 'ITEM-1', warehouse: 'Stores & Shipping "A" - RC', qty: 1,
  }]);
});

test('a receipt with no eligible destinations cannot post a blank warehouse', async () => {
  const receipt = setup({ ...noStock, receipt_destinations: [] });

  await receipt.lookup();
  await receipt.save();

  assert.equal(receipt.available(), '0');
  assert.equal(receipt.warehouse().value, '');
  assert.equal(receipt.posts.length, 0);
  assert.equal(receipt.feedback.textContent, 'Please fill all fields with valid values');
});

test('looking up the same depleted batch again keeps its eligible destination for saving', async () => {
  const receipt = setup({ ...noStock, receipt_destinations: ['Reserve - RC', 'Shipping - RC'] });
  await receipt.lookup();
  receipt.warehouse().value = 'Shipping - RC';

  await receipt.lookup();

  assert.equal(receipt.warehouse().value, 'Shipping - RC');
  assert.equal(receipt.available(), '0');
  await receipt.save();
  assert.deepEqual(receipt.posts[0].items, [{
    batch_no: 'BATCH-1', item_code: 'ITEM-1', warehouse: 'Shipping - RC', qty: 1,
  }]);
});

test('looking up the same depleted batch clears a destination that becomes ineligible', async () => {
  let destinations = ['Reserve - RC', 'Shipping - RC'];
  const receipt = setup(() => ({ ...noStock, receipt_destinations: destinations }));
  await receipt.lookup();
  receipt.warehouse().value = 'Shipping - RC';

  destinations = ['Reserve - RC'];
  await receipt.lookup();
  await receipt.save();

  assert.equal(receipt.warehouse().value, '');
  assert.deepEqual(receipt.warehouse().options.map(option => option.value), ['', 'Reserve - RC']);
  assert.equal(receipt.posts.length, 0);
});

test('a newly depleted batch does not use its former stock warehouse as a selected destination', async () => {
  let details = {
    ...noStock, batch_qty: 4, warehouses: [{ warehouse: 'Reserve - RC', available_qty: 4 }],
  };
  const receipt = setup(() => details);
  await receipt.lookup();
  assert.equal(receipt.warehouse().value, 'Reserve - RC');

  details = { ...noStock, receipt_destinations: ['Reserve - RC', 'Shipping - RC'] };
  await receipt.lookup();
  await receipt.save();

  assert.equal(receipt.available(), '0');
  assert.equal(receipt.warehouse().value, '');
  assert.equal(receipt.posts.length, 0);
});

test('clearing a depleted batch removes its destinations from the same row', async () => {
  const receipt = setup({ ...noStock, receipt_destinations: ['Reserve - RC'] });
  await receipt.lookup();
  receipt.warehouse().value = 'Reserve - RC';

  receipt.editBatch('');

  assert.equal(receipt.warehouse().tagName, 'INPUT');
  assert.equal(receipt.warehouse().readOnly, true);
  assert.equal(receipt.warehouse().value, '');
  assert.equal(receipt.available(), '');
});

test('changing a depleted batch blocks saving until the new batch details arrive', async () => {
  let resolveStock;
  const pendingStock = new Promise(resolve => { resolveStock = resolve; });
  const receipt = setup(batch => batch === 'BATCH-1'
    ? { ...noStock, receipt_destinations: ['Reserve - RC'] }
    : pendingStock);
  await receipt.lookup();
  receipt.warehouse().value = 'Reserve - RC';

  receipt.editBatch('BATCH-2');
  const lookup = receipt.lookup();
  await receipt.save();
  const postsBeforeLookupFinished = receipt.posts.length;
  resolveStock({
    item_code: 'ITEM-2', batch_qty: 4, warehouses: [{ warehouse: 'Stock - RC', available_qty: 4 }],
  });
  await lookup;

  assert.equal(postsBeforeLookupFinished, 0, 'must not post the previous destination while looking up the new batch');
  assert.equal(receipt.available(), '4');
  await receipt.save();
  assert.deepEqual(receipt.posts[0].items, [{
    batch_no: 'BATCH-2', item_code: 'ITEM-2', warehouse: 'Stock - RC', qty: 1,
  }]);
});

test('a receipt still uses its actual stocked warehouse and available quantity', async () => {
  const receipt = setup({
    ...noStock, batch_qty: 4, warehouses: [{ warehouse: 'Stock - RC', available_qty: 4 }],
  });

  await receipt.lookup();

  assert.equal(receipt.warehouse().value, 'Stock - RC');
  assert.equal(receipt.available(), '4');
});

test('an unknown batch offers no destination', async () => {
  const receipt = setup({}, { error: true });

  await receipt.lookup();
  await receipt.save();

  assert.equal(receipt.warehouse().value, '');
  assert.equal(receipt.warehouse().tagName, 'INPUT');
  assert.equal(receipt.posts.length, 0);
});

test('issue lookup does not request or display receipt destinations', async () => {
  const issue = setup({ ...noStock, receipt_destinations: ['Receipts - RC'] }, { issue: true });

  await issue.lookup();

  assert.equal(issue.lookups[0].searchParams.has('include_receipt_destinations'), false);
  assert.equal(issue.warehouse().value, '');
  assert.equal(issue.warehouse().tagName, 'INPUT');
});
