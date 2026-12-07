const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const page = readFileSync(path.resolve(__dirname, '../../www/stock_entry.html'), 'utf8');
const loadError = page.match(/data-error="{{ _\('([^']+)'\) \| e }}"/)?.[1];

class Element extends EventTarget {
  children = [];
  dataset = {};
  textContent = '';
  value = '';

  append(child) {
    this.children.push(child);
  }

  replaceChildren() {
    this.children = [];
  }
}

function openPortal() {
  const document = new Element();
  const requests = [];
  const timers = new Map();
  let timerId = 0;
  const views = [
    ['#receipt', 'Material Receipt'],
    ['#issue', 'Material Issue'],
    ['#edit-batch-view', ''],
  ].map(([target, type]) => {
    const button = new Element();
    button.dataset.tabTarget = target;
    const panel = new Element();
    panel.dataset.stockEntryType = type;
    const search = new Element();
    const notice = new Element();
    notice.dataset = { loading: 'Loading records…', empty: 'No matching records.', error: loadError };
    const table = new Element();
    table.querySelector = () => body;
    table.dataset = { draft: 'Draft', submitted: 'Submitted', cancelled: 'Cancelled' };
    const body = new Element();
    const paging = new Element();
    const previous = new Element();
    const next = new Element();
    const elements = new Map([
      ['.stock-list-search', search], ['.stock-list-notice', notice], ['table', table],
      ['.stock-list-paging', paging], ['.stock-list-previous', previous], ['.stock-list-next', next],
    ]);
    panel.querySelector = selector => elements.get(selector);
    return { button, target, panel, search, notice, table, body, paging, previous, next };
  });
  document.querySelectorAll = () => views.map(view => view.button);
  document.querySelector = selector => selector === '.tab-btn.active'
    ? views[0].button
    : views.find(view => view.target === selector).panel;
  document.createElement = () => new Element();

  const script = page.match(/<script src="\/assets\/dana_erp\/js\/(stock_lists\.js)"><\/script>/)?.[1];
  if (script) {
    runInNewContext(readFileSync(path.resolve(__dirname, '../../public/js', script), 'utf8'), {
      document,
      URLSearchParams,
      setTimeout(callback) {
        timers.set(++timerId, callback);
        return timerId;
      },
      clearTimeout: id => timers.delete(id),
      fetch: (url, options) => new Promise(resolve => {
        const request = new URL(url, 'http://portal.test');
        requests.push({
          method: request.pathname,
          args: Object.fromEntries(request.searchParams),
          credentials: options.credentials,
          respond(rows, ok = true) {
            resolve({ ok, json: async () => ({ message: rows }) });
          },
        });
      }),
    });
    document.dispatchEvent(new Event('DOMContentLoaded'));
  }

  return {
    views,
    requests,
    type(view, text) {
      view.search.value = text;
      view.search.dispatchEvent(new Event('input'));
    },
    finishTyping() {
      for (const [id, callback] of timers) {
        timers.delete(id);
        callback();
      }
    },
  };
}

const tick = () => new Promise(setImmediate);
const click = element => element.dispatchEvent(new Event('click'));
const cells = view => view.body.children.map(row => row.children.map(cell => cell.textContent));

const stockListMethod = '/api/method/dana_erp.stock.get_stock_entry_list';

function expectQuery(request, entryType, term = '', start = 0) {
  assert.ok(request, 'The tab should request records from Frappe');
  assert.equal(request.credentials, 'same-origin');
  if (entryType) {
    assert.equal(request.method, stockListMethod);
    assert.deepEqual(request.args, { entry_type: entryType, search: term, start: String(start) });
    return;
  }

  const filters = term ? { name: ['like', `%${term}%`] } : {};
  assert.equal(request.method, '/api/method/frappe.client.get_list');
  assert.equal(request.args.doctype, 'Batch');
  assert.deepEqual(JSON.parse(request.args.filters), filters);
  assert.deepEqual(JSON.parse(request.args.fields), ['name', 'item']);
  assert.equal(request.args.order_by, 'modified desc, name desc');
  assert.equal(Number(request.args.limit_start), start);
  assert.equal(Number(request.args.limit_page_length), 21);
}

test('a v3 account can see a known row in both Stock Entry tabs', async () => {
  const portal = openPortal();

  for (const [index, name] of ['REC-0042', 'ISS-0042'].entries()) {
    const view = portal.views[index];
    if (index) click(view.button);
    const request = portal.requests.at(-1);
    const allowed = request.method === stockListMethod;
    request.respond(allowed ? [{ name, posting_date: '2026-12-01', docstatus: 1 }] : null, allowed);
    await tick();

    assert.deepEqual(cells(view), [[name, '2026-12-01', 'Submitted']], view.notice.textContent);
  }
});

test('each tab opens its own list, searches by record number, and restores it when cleared', async () => {
  const portal = openPortal();
  assert.equal(portal.requests.length, 1, 'Opening the portal should load Material Receipt');
  const fixtures = [
    ['Material Receipt',
      { name: 'REC-0042', posting_date: '2026-12-01', docstatus: 0 }, ['REC-0042', '2026-12-01', 'Draft']],
    ['Material Issue',
      { name: 'ISS-0042', posting_date: '2026-12-02', docstatus: 1 }, ['ISS-0042', '2026-12-02', 'Submitted']],
    ['', { name: 'BATCH-0042', item: 'ITEM-1' }, ['BATCH-0042', 'ITEM-1']],
  ];

  for (const [index, [entryType, row, rendered]] of fixtures.entries()) {
    const view = portal.views[index];
    if (index) click(view.button);
    const opening = portal.requests.at(-1);
    expectQuery(opening, entryType);
    opening.respond([row]);
    await tick();
    assert.deepEqual(cells(view), [rendered]);
    assert.equal(view.table.hidden, false);

    portal.type(view, ' 0042 ');
    portal.finishTyping();
    const search = portal.requests.at(-1);
    expectQuery(search, entryType, '0042');
    search.respond([row]);
    await tick();
    assert.deepEqual(cells(view), [rendered]);

    portal.type(view, '');
    portal.finishTyping();
    const cleared = portal.requests.at(-1);
    expectQuery(cleared, entryType);
    cleared.respond([row]);
    await tick();
    assert.deepEqual(cells(view), [rendered]);
  }
});

test('a new search hides stale rows and ignores slow responses, including during typing', async () => {
  const portal = openPortal();
  const [receipt] = portal.views;
  const old = portal.requests[0];
  assert.ok(old, 'Opening the portal should load Material Receipt');

  portal.type(receipt, 'missing');
  old.respond([{ name: 'OLD', posting_date: '2026-12-01', docstatus: 0 }]);
  await tick();
  assert.deepEqual(cells(receipt), []);
  assert.equal(receipt.notice.textContent, 'Loading records…');
  portal.finishTyping();

  portal.type(receipt, 'latest');
  portal.finishTyping();
  portal.requests[2].respond([{ name: 'latest', posting_date: '2026-12-02', docstatus: 2 }]);
  await tick();
  portal.requests[1].respond([]);
  await tick();
  assert.deepEqual(cells(receipt), [['latest', '2026-12-02', 'Cancelled']]);

  portal.type(receipt, 'no match');
  portal.finishTyping();
  portal.requests.at(-1).respond([]);
  await tick();
  assert.equal(receipt.notice.textContent, 'No matching records.');
  assert.equal(receipt.table.hidden, true);

  portal.type(receipt, 'denied');
  portal.finishTyping();
  portal.requests.at(-1).respond(null, false);
  await tick();
  assert.equal(receipt.notice.textContent, 'Could not load records. Select this tab again to retry.');
  assert.equal(receipt.paging.hidden, true);

  const failedRequest = portal.requests.at(-1);
  click(receipt.button);
  const retry = portal.requests.at(-1);
  assert.notEqual(retry, failedRequest);
  expectQuery(retry, 'Material Receipt', 'denied');
  retry.respond([{ name: 'REC-denied', posting_date: '2026-12-02', docstatus: 0 }]);
  await tick();
  assert.deepEqual(cells(receipt), [['REC-denied', '2026-12-02', 'Draft']]);
});

test('paging keeps the search filters and renders only the requested page', async () => {
  const portal = openPortal();
  const batch = portal.views[2];
  click(batch.button);
  portal.type(batch, 'LOT');
  portal.finishTyping();
  const first = portal.requests.at(-1);
  expectQuery(first, '', 'LOT');
  first.respond(Array.from({ length: 21 }, (_, index) => ({ name: `LOT-${index}`, item: 'ITEM' })));
  await tick();
  assert.equal(cells(batch).length, 20);
  assert.equal(batch.previous.disabled, true);
  assert.equal(batch.next.disabled, false);

  click(batch.next);
  const next = portal.requests.at(-1);
  expectQuery(next, '', 'LOT', 20);
  next.respond([{ name: 'LOT-20', item: 'ITEM' }]);
  await tick();
  assert.deepEqual(cells(batch), [['LOT-20', 'ITEM']]);
  assert.equal(batch.next.disabled, true);

  click(batch.previous);
  expectQuery(portal.requests.at(-1), '', 'LOT');
});
