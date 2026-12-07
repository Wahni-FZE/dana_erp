const assert = require("node:assert/strict");
const test = require("node:test");
const vm = require("node:vm");

const scripts = [
    ...require("../../client_script_defaults.json"),
    ...require("../../fixtures/client_script.json"),
];
const definition = scripts.find((row) => row.name === "Production Plan-Client" && row.enabled);

test("Book RM sends large lookups in POST bodies and creates the Material Transfer draft", () => {
    let refresh;
    const calls = new Map();
    const buttons = new Map();
    const drafts = [];
    const doc = {
        doctype: "Production Plan",
        name: "MFG-PP-TEST",
        docstatus: 1,
        company: "Dana",
        for_warehouse: "Stores - D",
        po_items: Array.from({ length: 49 }, (_, index) => ({
            item_code: "Finished Item " + index,
            planned_qty: 100,
            description: "Finished item to be made from stocked materials. ".repeat(5),
        })),
    };
    const materials = Array.from({ length: 49 }, (_, index) => ({
        item_code: "RM-" + index,
        quantity: 2,
        actual_qty: index === 48 ? 1 : 2,
        uom: "Nos",
    }));
    const eligible = materials.slice(0, 48).map(({ item_code, quantity, uom }) => ({
        item_code, qty: quantity, uom,
    }));
    const frm = {
        doc,
        add_custom_button: (label, action) => buttons.set(label, action),
    };
    const element = {};
    for (const method of ["closest", "parent", "find", "remove", "append", "on"]) {
        element[method] = () => element;
    }
    const frappe = {
        ui: {
            form: {
                on(doctype, events) {
                    assert.equal(doctype, "Production Plan");
                    refresh = events.refresh;
                },
            },
        },
        call: (options) => calls.set(options.method, options),
        db: {
            get_value(doctype, name, field, callback) {
                assert.deepEqual([doctype, name, field], ["Company", "Dana", "booked_rm_warehouse"]);
                callback({ booked_rm_warehouse: "Booked RM - D" });
            },
            insert(draft) {
                drafts.push(JSON.parse(JSON.stringify(draft)));
                return Promise.resolve({ name: "MAT-STE-TEST" });
            },
        },
        render_template() {},
        templates: {},
    };
    vm.runInNewContext(definition.script, {
        frappe,
        $: () => element,
        __: (label) => label,
        console: { log() {} },
        window: { open() {} },
    });

    refresh(frm);

    const planLookup = calls.get("erpnext.manufacturing.doctype.production_plan.production_plan.get_items_for_material_requests");
    assert.deepEqual(planLookup.args.doc, doc);
    assert.equal(planLookup.args.doc.ignore_existing_ordered_qty, 1);
    assert.equal(buttons.size, 0);
    planLookup.callback({ message: materials });

    const materialLookup = calls.get("dana.api.get_details_for_stock_entry_item");
    assert.deepEqual(materialLookup.args.pp_items, materials);
    assert.equal(buttons.size, 0);
    materialLookup.callback({ message: eligible });

    assert.deepEqual([...buttons.keys()], ["Book RM"]);
    buttons.get("Book RM")();
    assert.deepEqual(drafts, [{
        doctype: "Stock Entry",
        stock_entry_type: "Material Transfer",
        company: "Dana",
        production_plan: "MFG-PP-TEST",
        from_warehouse: "Stores - D",
        to_warehouse: "Booked RM - D",
        items: eligible,
    }]);

    assert.deepEqual({
        get_items_for_material_requests: planLookup.type ?? "POST",
        get_details_for_stock_entry_item: materialLookup.type ?? "POST",
        get_open_count: calls.get("dana.api.get_open_count").type,
    }, {
        get_items_for_material_requests: "POST",
        get_details_for_stock_entry_item: "POST",
        get_open_count: "GET",
    });
});
