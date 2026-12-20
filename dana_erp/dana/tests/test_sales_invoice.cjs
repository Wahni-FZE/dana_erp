const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = fs.readFileSync(path.resolve(__dirname, "../../public/js/sales_invoice.js"), "utf8");

function form({ status = 0, layout = false, retained = false } = {}) {
	const handlers = new Map();
	const calls = [];
	const updates = [];
	const item = {
		name: "ROW",
		item_code: "ITEM",
		conversion_factor: 2,
		uom: "Box",
		rate: 50,
		sales_order: "SO",
		so_detail: "DETAIL",
		warehouse: "DEST",
	};
	const frm = {
		doc: {
			name: "INV /1",
			docstatus: status,
			company: "Buyer",
			update_stock: 1,
			items: [item],
			total_taxes_and_charges: 24,
			customer_address: "ADDR",
		},
		doctype_layout: layout,
		set_value: (field, value) => updates.push([field, value]),
		refresh_field: () => {},
		dirty: () => updates.push("dirty"),
		cscript: { calculate_taxes_and_totals: () => updates.push("totals") },
	};

	const context = vm.createContext({
		__: (value) => value,
		frappe: {
			flags: {},
			boot: { dana_retained_client_scripts: retained ? ["Sales Invoice-Form"] : [] },
			throw(message) {
				throw new Error(message);
			},
			model: {
				copy_doc(row, amend, doc, field) {
					assert.equal(amend, false);
					const copy = { ...row, name: "NEW", sales_order: null, so_detail: null };
					doc[field].push(copy);
					return copy;
				},
			},
			ui: {
				form: {
					on(doctype, events) {
						for (const [event, handler] of Object.entries(events)) {
							const key = doctype + ":" + event;
							assert.ok(!handlers.has(key));
							handlers.set(key, handler);
						}
					},
				},
				Dialog: class {
					constructor(options) {
						this.options = options;
					}
					show() {
						calls.push(this);
					}
					hide() {}
				},
			},
			db: {
				get_value: async (_doctype, address) => {
					assert.equal(address, "ADDR");
					return { message: { country: "United Arab Emirates", emirate: "Dubai" } };
				},
			},
			call(options) {
				calls.push(options);
			},
		},
	});
	const load = () => vm.runInContext(script, context);
	load();

	return {
		frm,
		calls,
		updates,
		handlers,
		load,
		trigger(event, name = null) {
			const doctype = name ? "Sales Invoice Item" : "Sales Invoice";
			handlers.get(doctype + ":" + event)?.(frm, doctype, name);
		},
	};
}

test("selecting several batches preserves order references, pricing and the receiving company", () => {
	const page = form();
	// The user changed the receiving warehouse to DEST after an earlier selection.
	page.frm.doc.items[0].o_warehouse = "OLD-DEST";
	page.trigger("select_batch", "ROW");
	const request = page.calls[0];
	assert.equal(request.method, "dana_erp.sales_invoice.get_batch_no_and_qty");
	assert.equal(request.args.item_code, "ITEM");
	request.callback({
		message: [
			{ item_code: "ITEM", batch_no: "B1", qty: 6, warehouse: "WH", company: "Buyer" },
			{ item_code: "ALT", batch_no: "B2", qty: 4, warehouse: "OTHER", company: "Seller" },
		],
	});
	const dialog = page.calls[1];
	const table = dialog.options.fields.find((field) => field.fieldname === "batches");
	assert.throws(() => dialog.options.primary_action(), /at least one batch/);
	for (const row of table.data) row.__checked = 1;
	dialog.options.primary_action();
	const [first, second] = page.frm.doc.items;
	assert.equal(first.name, "ROW");
	assert.equal(first.qty, 3);
	assert.equal(first.batch_no, "B1");
	assert.equal(first.warehouse, "WH");
	assert.equal(first.o_warehouse, "DEST");
	assert.equal(second.qty, 2);
	assert.equal(second.item_code, "ITEM");
	assert.equal(second.warehouse, "DEST");
	assert.equal(second.rate, 50);
	assert.equal(second.sales_order, "SO");
	assert.equal(second.so_detail, "DETAIL");
	assert.deepEqual(JSON.parse(second.repack_info), {
		dana_batch: "select",
		item_code: "ITEM",
		batch_no: "B2",
		warehouse: "OTHER",
	});
	assert.deepEqual(page.updates, ["dirty", "totals"]);
});

test("submitted invoices, missing rows and custom layouts dispatch no selection", () => {
	for (const options of [{ status: 1 }, { layout: true }, {}]) {
		const page = form(options);
		page.trigger("refresh");
		page.trigger("select_batch", options.status || options.layout ? "ROW" : "MISSING");
		assert.deepEqual(page.calls, []);
	}
});

test("posted batches cannot be silently replaced", () => {
	const page = form();
	page.frm.doc.items[0].repack_info = JSON.stringify({ dana_batch: "posted" });
	assert.throws(() => page.trigger("select_batch", "ROW"), /Remove this row/);
	assert.deepEqual(page.calls, []);
});

test("place of supply registers once and saving does not issue another write", async () => {
	const page = form();
	page.load();
	page.trigger("setup");
	page.trigger("customer_address");
	page.trigger("after_save");
	await Promise.resolve();
	assert.deepEqual(page.updates, [
		["d_place_of_supply", "Dubai"],
		["d_place_of_supply", "Dubai"],
	]);
	assert.deepEqual(page.calls, []);
});

test("a retained legacy record owns both invoice and item events", () => {
	const page = form({ retained: true });
	assert.equal(page.handlers.size, 0);
});
