const assert = require("node:assert/strict");
const { existsSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const defaultsPath = path.join(__dirname, "../../client_script_defaults.json");
const scriptPath = existsSync(defaultsPath) ? defaultsPath : "../../fixtures/client_script.json";
const scripts = require(scriptPath);

function loadForm(doctype, childDoctype, warehouse = "Warehouse A") {
    const handlers = [];
    const calls = [];
    const queries = new Map();
    const visibility = [];
    const locals = {
        [childDoctype]: {
            "row-a": { item_code: "ITEM-A" },
            "row-b": { item_code: "ITEM-B" },
        },
    };
    const frm = {
        doc: { set_warehouse: warehouse, docstatus: 0 },
        fields_dict: {
            items: {
                grid: { toggle_display: (...args) => visibility.push(args) },
            },
        },
        set_query(field, table, query) {
            queries.set(table + "." + field, query);
        },
        add_custom_button() {},
    };
    const frappe = {
        ui: { form: { on: (dt, events) => handlers.push({ dt, events }) } },
        call: (options) => calls.push(options),
    };
    const script = scripts.find((row) => row.name === doctype + "-Client" && row.enabled);
    assert.ok(script, doctype + " has an active app default");
    vm.runInNewContext(script.script, { frappe, locals });
    for (const { dt, events } of handlers) {
        if (dt === doctype) {
            events.setup?.(frm);
            events.refresh?.(frm);
        }
    }
    return { calls, queries, frm, visibility };
}

for (const [doctype, childDoctype] of [
    ["Stock Entry", "Stock Entry Detail"],
    ["Sales Order", "Sales Order Item"],
]) {
    test(doctype + " searches batches only for the current row on demand", () => {
        const { calls, queries, frm } = loadForm(doctype, childDoctype);
        const preloads = calls.filter((call) => /\.get_valid_batches(?:_of_item)?$/.test(call.method));
        assert.equal(preloads.length, 0, doctype + " refresh must not prefetch batches");

        const query = queries.get("items.batch_no");
        assert.equal(typeof query, "function");
        for (const [row, itemCode] of [["row-a", "ITEM-A"], ["row-b", "ITEM-B"]]) {
            const lookup = query(frm.doc, childDoctype, row);
            assert.deepEqual(JSON.parse(JSON.stringify(lookup)), {
                query: "dana_erp.batch_utils.search_valid_batches",
                filters: { item_code: itemCode },
            });
        }
    });
}

test("Sales Order shows Batch No when a warehouse is selected", () => {
    assert.deepEqual(loadForm("Sales Order", "Sales Order Item").visibility, [["batch_no", true]]);
    assert.deepEqual(loadForm("Sales Order", "Sales Order Item", "").visibility, [["batch_no", false]]);
});

test("Pick List has no active Dana default overriding the native batch lookup", () => {
    assert.ok(!scripts.some((row) => row.name === "Pick List-Client" && row.enabled));
});
