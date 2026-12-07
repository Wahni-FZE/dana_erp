const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const app = path.resolve(__dirname, "../..");
const fixture = JSON.parse(fs.readFileSync(path.join(app, "fixtures/client_script.json")));
const former = fixture.find((script) => script.name === "Sales Invoice-Form");
const script =
	former?.script ?? fs.readFileSync(path.join(app, "public/js/sales_invoice.js"), "utf8");

function form({
	tally = false,
	status = 0,
	hasField = true,
	layout = false,
	retained = false,
} = {}) {
	const handlers = new Map();
	const buttons = new Map();
	const calls = [];
	const updates = [];
	const rows = [];
	const downloads = [];
	const selectBatch = { fieldname: "select_batch" };
	const hiddenColumns = new Set();
	const grid = {
		get_docfield: () => (hasField ? selectBatch : undefined),
		set_column_disp_in_list_view(field, show) {
			assert.equal(field, "select_batch");
			assert.equal(show, false);
			hiddenColumns.add(field);
		},
		get_row: (name) => rows.find((row) => row.name === name),
	};
	const item = { name: "ROW", item_code: "ITEM", conversion_factor: 2, uom: "Box" };
	const frm = {
		doc: {
			name: "INV /1",
			docstatus: status,
			items: [item],
			total_taxes_and_charges: 24,
			customer_address: "ADDR",
		},
		doctype_layout: layout,
		fields_dict: { items: { grid } },
		add_custom_button: (label, action) => buttons.set(label, action),
		set_value: (field, value) => updates.push([field, value]),
		add_child: (_table, row) => frm.doc.items.push(row),
		refresh_field: () => {},
	};
	const makeRow = (name) => {
		const row = {
			name,
			columnVisible: () => !hiddenColumns.has("select_batch"),
			editorVisible: hasField,
			grid_form: { fields_dict: hasField ? { select_batch: {} } : {} },
			toggle_display(field, show) {
				assert.equal(field, "select_batch");
				this.editorVisible = show;
			},
		};
		rows.push(row);
		return row;
	};
	const context = vm.createContext({
		__: (value) => value,
		cur_frm: frm,
		locals: tally ? { "Sales Invoice Item": { ROW: item } } : undefined,
		console: { log() {} },
		window: {},
		jQuery: { isEmptyObject: () => false },
		$: {
			ajax(options) {
				downloads.push(options.url);
				options.success({ xml: true });
				options.complete();
			},
		},
		frappe: {
			flags: {},
			boot: {
				versions: tally ? { erpnext_tally: "1.0.0" } : {},
				dana_retained_client_scripts: retained ? ["Sales Invoice-Form"] : [],
			},
			ui: {
				form: {
					on(doctype, events) {
						for (const [event, handler] of Object.entries(events)) {
							const key = `${doctype}:${event}`;
							if (!handlers.has(key)) handlers.set(key, []);
							handlers.get(key).push(handler);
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
					get_values() {
						return {
							item_details_table: [
								{ ...this.options.fields[2].data[0], __checked: 1 },
							],
						};
					}
				},
			},
			db: {
				get_value: async (_doctype, address) => {
					assert.equal(address, "ADDR");
					return { message: { country: "United Arab Emirates", emirate: "Dubai" } };
				},
				set_value: (...args) => updates.push(args),
			},
			call(options) {
				calls.push(options);
			},
			show_progress() {},
			hide_progress() {},
			urllib: { get_full_url: (url) => url },
		},
	});
	const load = () => vm.runInContext(script, context);
	load();

	return {
		frm,
		buttons,
		calls,
		updates,
		downloads,
		handlers,
		load,
		makeRow,
		context,
		trigger(event, name = null) {
			const doctype = name ? "Sales Invoice Item" : "Sales Invoice";
			for (const handler of handlers.get(`${doctype}:${event}`) ?? []) {
				handler(frm, doctype, name);
			}
		},
	};
}

for (const status of [0, 1]) {
	test(`without Tally, status ${status} hides the column across row rebuilds`, () => {
		const page = form({ status });
		page.trigger("refresh");
		assert.ok(!page.makeRow("ROW").columnVisible());
		assert.ok(!page.makeRow("ADDED").columnVisible());
	});
}

test("without Tally, a submitted invoice omits Export", () => {
	const page = form({ status: 1 });
	page.trigger("refresh");
	assert.ok(!page.buttons.has("Tally Export"));
});

test("without Tally, opening, reopening and adding a row keeps Select Batch hidden", () => {
	const page = form();
	for (const name of ["ROW", "ADDED"]) {
		const row = page.makeRow(name);
		for (let render = 0; render < 2; render++) {
			row.editorVisible = true;
			page.trigger("form_render", name);
			assert.equal(row.editorVisible, false);
		}
	}
});

test("without Tally, dispatch reads no row and makes no request", () => {
	const page = form();
	page.trigger("select_batch", "MISSING");
	assert.deepEqual(page.calls, []);
});

test("without the optional Select Batch field, invoice and row rendering still work", () => {
	const page = form({ hasField: false });
	page.makeRow("ROW");
	page.trigger("refresh");
	page.trigger("form_render", "ROW");
});

test("with Tally, the draft grid and editor retain the batch dialog and row selection", () => {
	const page = form({ tally: true });
	page.trigger("refresh");
	assert.ok(!page.buttons.has("Tally Export"));
	const row = page.makeRow("ROW");
	page.trigger("form_render", "ROW");
	assert.ok(row.columnVisible() && row.editorVisible);
	page.trigger("select_batch", "ROW");
	const request = page.calls[0];
	assert.equal(request.method, "erpnext_tally.erpnext_tally.api.get_batch_no_and_qty");
	assert.equal(request.args.item_code, "ITEM");
	request.callback({
		message: [{ item_code: "ITEM", batch_no: "BATCH", qty: 6, warehouse: "WH" }],
	});
	const dialog = page.calls[1];
	assert.equal(dialog.options.title, "Select Batch");
	dialog.options.primary_action();
	assert.equal(page.frm.doc.items.length, 1);
	assert.equal(page.frm.doc.items[0].batch_no, "BATCH");
	assert.equal(page.frm.doc.items[0].qty, 3);
});

test("with Tally, the submitted toolbar still downloads the original export", () => {
	const page = form({ tally: true, status: 1 });
	page.trigger("refresh");
	page.buttons.get("Tally Export")();
	assert.deepEqual(page.downloads, [
		"/api/method/erpnext_tally.erpnext_tally.api.export_tally_xml?doc_no=INV%20%2F1",
	]);
	assert.equal(page.context.window.location, page.downloads[0]);
});

test("form script registration preserves one set of place of supply and tax handlers", async () => {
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
	assert.equal(page.calls.length, 1);
	assert.equal(page.calls[0].method, "dana.validations.number_in_words");
	assert.equal(page.calls[0].args.num, 24);
	page.calls[0].callback({ message: "Twenty-four" });
	assert.deepEqual(page.updates.at(-1), [
		"Sales Invoice",
		"INV /1",
		"total_tax_in_words",
		"Twenty-four",
	]);
	assert.equal(page.handlers.get("Sales Invoice Item:select_batch").length, 1);
});

test("a retained legacy record owns both invoice and item events", () => {
	const page = form({ retained: true });
	assert.equal(page.handlers.size, 0);
});

test("custom layouts do not run the standard invoice or item handlers", () => {
	const page = form({ layout: true, tally: true, status: 1 });
	page.makeRow("ROW");
	page.trigger("setup");
	page.trigger("customer_address");
	page.trigger("refresh");
	page.trigger("after_save");
	page.trigger("form_render", "ROW");
	page.trigger("select_batch", "ROW");
	assert.equal(page.buttons.size, 0);
	assert.deepEqual(page.calls, []);
	assert.deepEqual(page.updates, []);
});
