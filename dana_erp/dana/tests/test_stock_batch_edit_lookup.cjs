const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const script = readFileSync(path.join(__dirname, '../../public/js/stock.js'), 'utf8');
const batchFields = [
  'item-code', 'qty', 'warehouse', 'machine', 'operator', 'book-salesperson',
  'physical-location-label', 'physical-location', 'comments',
];

function batchReply(batch, overrides = {}) {
  return Response.json({ message: {
    status: 'success',
    message: {
      item_code: `Item ${batch}`,
      batch_qty: 5,
      warehouses: [{ warehouse: `Warehouse ${batch}`, available_qty: 5 }],
      machine_name: `Machine ${batch}`,
      operator_name: `Operator ${batch}`,
      book_for_salesperson: `Salesperson ${batch}`,
      custom_physical_locations: `Location ${batch}`,
      custom_comments: `Comments ${batch}`,
      ...overrides,
    },
  } });
}

function setup() {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) {
      const handlers = new Map();
      const classes = new Set();
      let value = '';
      elements.set(id, {
        get value() { return value; },
        set value(nextValue) { value = String(nextValue); },
        disabled: false,
        classList: {
          add: (...names) => names.forEach(name => classes.add(name)),
          remove: (...names) => names.forEach(name => classes.delete(name)),
          contains: name => classes.has(name),
        },
        addEventListener: (event, handler) => handlers.set(event, handler),
        fire: (event, value) => handlers.get(event)?.(value),
      });
    }
    return elements.get(id);
  }

  const posts = [];
  let answerLookup;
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
        posts.push({ url, payload: JSON.parse(options.body.get('data')) });
        return Response.json({ message: { status: 'success' } });
      }
      assert.equal(url, '/api/method/dana_erp.stock.get_batch_details?batch_no=' +
        encodeURIComponent(element('eb-batch-no').value.trim()));
      return answerLookup();
    },
  });

  const batchNumber = element('eb-batch-no');
  const field = name => element(`eb-${name}`);
  const saveButton = element('edit-batch-save');
  const save = () => element('edit-batch-form').fire('submit', { preventDefault() {} });
  return {
    field,
    posts,
    message: element('edit-batch-message'),
    saveButton,
    enterBatch(batch) {
      batchNumber.value = batch;
      batchNumber.fire('input');
    },
    lookup(reply) {
      answerLookup = reply;
      return batchNumber.fire('blur', { relatedTarget: null });
    },
    async clickUpdateFromBatchNumber(reply, relatedTarget = saveButton) {
      answerLookup = reply;
      const blur = batchNumber.fire('blur', { relatedTarget });
      if (!saveButton.disabled) await save();
      await blur;
    },
    cancel: () => element('edit-batch-cancel').fire('click'),
    save,
  };
}

test('changing the batch clears the typed location immediately and displays the new saved location', async () => {
  const form = setup();
  form.enterBatch('A');
  await form.lookup(() => batchReply('A'));
  form.field('physical-location').value = 'Typed for A';

  form.enterBatch('B');
  const beforeLookup = form.field('physical-location').value;
  await form.lookup(() => batchReply('B'));
  assert.equal(beforeLookup, '');
  assert.equal(form.field('physical-location').value, '');
  assert.equal(form.field('physical-location-label').value, 'Location B');
});

test('blurring the same trimmed batch keeps unsaved edits without another lookup', async () => {
  const form = setup();
  form.enterBatch('A');
  await form.lookup(() => batchReply('A'));
  form.field('comments').value = 'Edited comment A';
  form.field('physical-location').value = 'Typed for A';

  form.enterBatch(' A ');
  let lookups = 0;
  await form.lookup(() => {
    lookups++;
    return batchReply('A');
  });

  assert.equal(form.field('comments').value, 'Edited comment A');
  assert.equal(form.field('physical-location').value, 'Typed for A');
  assert.equal(lookups, 0);
  assert.equal(form.saveButton.disabled, false);
});

test('blurring an empty batch number clears the lookup message', async () => {
  const form = setup();
  form.enterBatch('UNKNOWN');
  await form.lookup(() => Response.json({ message: { status: 'error', message: 'Batch not found' } }));
  assert.equal(form.message.classList.contains('hidden'), false);

  form.enterBatch(' ');
  await form.lookup(() => assert.fail('An empty batch number must not trigger a lookup'));

  assert.equal(form.message.textContent, '');
  assert.equal(form.message.classList.contains('hidden'), true);
  assert.equal(form.saveButton.disabled, true);
});

test('Update Batch waits for the current lookup and sends the new batch values and edits', async () => {
  const form = setup();
  form.enterBatch('A');
  await form.lookup(() => batchReply('A'));
  form.field('physical-location').value = 'Typed for A';

  form.enterBatch('B');
  let completeLookup;
  const pending = new Promise(resolve => { completeLookup = resolve; });
  const lookup = form.lookup(() => pending);
  const disabledWhileLoading = form.saveButton.disabled;
  await form.save();
  const sentWhileLoading = form.posts.map(({ payload }) => payload);
  completeLookup(batchReply('B'));
  await lookup;

  assert.deepEqual(sentWhileLoading, []);
  assert.equal(disabledWhileLoading, true);
  assert.equal(form.saveButton.disabled, false);
  form.field('physical-location').value = 'Typed for B';
  form.field('comments').value = 'New comment B';
  await form.save();
  assert.deepEqual(form.posts, [{
    url: '/api/method/dana_erp.stock.update_batch_book_for_salesperson',
    payload: {
      batch_no: 'B',
      machine: 'Machine B',
      operator: 'Operator B',
      book_for_salesperson: 'Salesperson B',
      custom_physical_locations: 'Typed for B',
      custom_comments: 'New comment B',
    },
  }]);
});

test('one Update Batch click saves the loaded batch after refocusing Batch No', async () => {
  const form = setup();
  form.enterBatch('B');
  await form.lookup(() => batchReply('B'));
  form.field('physical-location').value = 'Typed for B';

  await form.clickUpdateFromBatchNumber(() => batchReply('B'));

  assert.equal(form.posts.length, 1);
  assert.equal(form.posts[0].payload.batch_no, 'B');
  assert.equal(form.posts[0].payload.custom_physical_locations, 'Typed for B');
});

test('one Update Batch click saves the edited comment when blur has no related target', async () => {
  const form = setup();
  form.enterBatch('B');
  await form.lookup(() => batchReply('B'));
  form.field('comments').value = 'Edited comment B';

  await form.clickUpdateFromBatchNumber(() => batchReply('B'), null);

  assert.equal(form.posts.length, 1);
  assert.equal(form.posts[0].payload.batch_no, 'B');
  assert.equal(form.posts[0].payload.custom_comments, 'Edited comment B');
});

test('a canceled lookup cannot replace the next batch details', async () => {
  const form = setup();
  form.enterBatch('A');
  let completeLookup;
  const pending = new Promise(resolve => { completeLookup = resolve; });
  const canceledLookup = form.lookup(() => pending);
  form.cancel();

  form.enterBatch('B');
  await form.lookup(() => batchReply('B'));
  completeLookup(batchReply('A'));
  await canceledLookup;

  assert.equal(form.field('physical-location-label').value, 'Location B');
  assert.equal(form.saveButton.disabled, false);
});

const failures = [
  ['unknown batch', 'UNKNOWN', () => Response.json({
    message: { status: 'error', message: 'Batch not found' },
  }), 'Batch not found'],
  ['invalid envelope for a new batch', 'B', () => Response.json({}),
    'Invalid response from server'],
  ['invalid details', 'B', () => Response.json({
    message: { status: 'success', message: {} },
  }), 'Invalid response from server'],
  ['invalid warehouse details', 'B', () => Response.json({
    message: { status: 'success', message: { item_code: 'Item B', warehouses: [{}] } },
  }), 'Invalid response from server'],
  ['invalid booking', 'B', () => batchReply('B', { book_for_salesperson: {} }),
    'Invalid response from server'],
  ['invalid machine', 'B', () => batchReply('B', { machine_name: 0 }),
    'Invalid response from server'],
  ['invalid operator', 'B', () => batchReply('B', { operator_name: false }),
    'Invalid response from server'],
  ['invalid location', 'B', () => batchReply('B', { custom_physical_locations: [] }),
    'Invalid response from server'],
  ['invalid comments', 'B', () => batchReply('B', { custom_comments: 10 }),
    'Invalid response from server'],
  ['HTTP failure', 'B', () => Response.json({}, { status: 503 }),
    'Error fetching batch details'],
];

for (const [label, batch, reply, error] of failures) {
  test(`${label} clears all batch fields and keeps the lookup error visible`, async () => {
    const form = setup();
    form.enterBatch('A');
    await form.lookup(() => batchReply('A'));
    form.field('book-salesperson').value = 'Typed booking';
    form.field('comments').value = 'Typed comment';
    form.field('physical-location').value = 'Typed location';

    form.enterBatch(batch);
    await form.lookup(reply);
    await form.save();
    assert.deepEqual(form.posts, []);
    assert.deepEqual(batchFields.map(name => form.field(name).value), batchFields.map(() => ''));
    assert.equal(form.saveButton.disabled, true);
    assert.equal(form.message.textContent, error);
    assert.equal(form.message.classList.contains('hidden'), false);
  });
}
