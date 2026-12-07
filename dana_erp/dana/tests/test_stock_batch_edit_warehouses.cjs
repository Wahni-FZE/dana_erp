const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const script = readFileSync(path.join(__dirname, '../../public/js/stock.js'), 'utf8');
const template = readFileSync(path.join(__dirname, '../../www/stock_entry.html'), 'utf8');

function setup() {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, {
        value: '',
        classList: { add() {}, remove() {} },
        addEventListener(event, handler) { this[event] = handler; },
      });
    }
    return elements.get(id);
  }

  const posts = [];
  let reply;
  runInNewContext(script, {
    AbortController,
    FormData,
    console: { error() {} },
    document: {
      addEventListener: (event, handler) => handler(),
      getElementById: element,
    },
    frappe: { csrf_token: 'test' },
    window: {},
    async fetch(url, options) {
      if (options.method === 'POST') {
        posts.push(JSON.parse(options.body.get('data')));
        return Response.json({ message: { status: 'success' } });
      }
      return reply;
    },
  });

  const batchNumber = element('eb-batch-no');
  return {
    enter(batch) {
      batchNumber.value = batch;
      batchNumber.input();
    },
    async lookup(warehouses, total) {
      reply = Response.json({ message: {
        status: 'success',
        message: { item_code: 'Item A', batch_qty: total, warehouses },
      } });
      await batchNumber.blur({});
    },
    async failLookup() {
      reply = Response.json({}, { status: 503 });
      await batchNumber.blur({});
      return element('edit-batch-message').textContent;
    },
    async updateComment(comment) {
      element('eb-comments').value = comment;
      await element('edit-batch-form').submit({ preventDefault() {} });
    },
    balances() {
      return {
        rows: element('eb-warehouse').value.split('\n').filter(Boolean),
        total: String(element('eb-qty').value),
      };
    },
    posts,
  };
}

const warehouses = [
  { warehouse: 'Warehouse A', available_qty: 2 },
  { warehouse: 'Warehouse B', available_qty: 3 },
];

test('Batch Edit shows both warehouse quantities and the server total as read-only values', async () => {
  const form = setup();
  form.enter('A');
  await form.lookup(warehouses, 5);

  assert.deepEqual(form.balances(), { rows: ['Warehouse A — 2', 'Warehouse B — 3'], total: '5' });
  assert.match(template, /<output id="eb-warehouse"/);
  assert.match(template, /<input id="eb-qty"[^>]*readonly/);
  assert.match(template, /<label for="eb-qty">.*Total Quantity.*<\/label>/);

  await form.updateComment('New comment');
  assert.deepEqual(form.posts, [{
    batch_no: 'A',
    machine: '',
    operator: '',
    book_for_salesperson: '',
    custom_physical_locations: '',
    custom_comments: 'New comment',
  }]);
});

test('Batch Edit replaces warehouse rows for one warehouse and shows zero for no balances', async () => {
  const form = setup();
  form.enter('A');
  await form.lookup(warehouses, 5);

  form.enter('B');
  assert.deepEqual(form.balances(), { rows: [], total: '' });

  await form.lookup([{ warehouse: 'Warehouse C', available_qty: 4 }], 4);
  assert.deepEqual(form.balances(), { rows: ['Warehouse C — 4'], total: '4' });

  form.enter('C');
  await form.lookup([], 0);
  assert.deepEqual(form.balances(), { rows: [], total: '0' });
});

test('a failed lookup for a different batch leaves no warehouse rows or total', async () => {
  const form = setup();
  form.enter('A');
  await form.lookup(warehouses, 5);
  assert.equal(form.balances().rows.length, 2);
  form.enter('B');
  assert.equal(await form.failLookup(), 'Error fetching batch details');
  assert.deepEqual(form.balances(), { rows: [], total: '' });
});
