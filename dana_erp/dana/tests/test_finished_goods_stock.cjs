const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = fs.readFileSync(
	path.join(__dirname, "../../public/js/finished_goods_stock.js"),
	"utf8"
);
const report = ["query-report", "DANA FINISHED GOODS STOCK"];

function desk() {
	let onChange;
	const frappe = {
		router: {
			on(event, handler) {
				assert.equal(event, "change");
				onChange = handler;
			},
		},
		datetime: { get_today: () => frappe.today },
		get_route: () => frappe.route,
	};
	vm.runInNewContext(script, { frappe });
	return (route, options = {}, today = "2026-12-16") => {
		Object.assign(frappe, { route, route_options: options, today });
		onChange();
		return frappe.route_options;
	};
}

test("reopening Finished Goods Stock picks up the new day and keeps the start date", () => {
	const open = desk();
	assert.deepEqual(open(report), { from_date: "2021-01-01", to_date: "2026-12-16" });
	assert.deepEqual(open(report, {}, "2026-12-17"), {
		from_date: "2021-01-01",
		to_date: "2026-12-17",
	});
});

test("explicit filters take precedence independently", () => {
	const open = desk();
	assert.deepEqual(open(report, { company: "Example", from_date: "2024-01-01" }), {
		company: "Example",
		from_date: "2024-01-01",
		to_date: "2026-12-16",
	});
	assert.deepEqual(open(report, { to_date: "2025-12-31" }), {
		from_date: "2021-01-01",
		to_date: "2025-12-31",
	});
});

test("other routes and prepared reports keep their filters", () => {
	const open = desk();
	assert.deepEqual(open(["query-report", "Stock Balance"]), {});
	assert.deepEqual(open(["Form", report[1]]), {});
	assert.deepEqual(open(report, { prepared_report_name: "PR-1" }), {
		prepared_report_name: "PR-1",
	});
});
