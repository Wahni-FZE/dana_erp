// Copyright (c) 2016, Fafadia Tech and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Batch-Wise Balance History New"] = {
	"filters": [
		{
			"fieldname":"company",
			"label": __("Company"),
			"fieldtype": "Link",
			"options": "Company",
			"default": frappe.defaults.get_user_default("Company")
		},
		{
			"fieldname":"from_date",
			"label": __("From Date"),
			"fieldtype": "Date",
			"width": "80",
			get default() {
				// Set Dana's dates after route filters so Frappe won't reapply saved dates.
				return frappe.query_report?.report_name === "DANA COIL STOCK"
					? null
					: frappe.sys_defaults.year_start_date;
			},
			"reqd": 1
		},
		{
			"fieldname":"to_date",
			"label": __("To Date"),
			"fieldtype": "Date",
			"width": "80",
			get default() {
				return frappe.query_report?.report_name === "DANA COIL STOCK"
					? null
					: frappe.datetime.get_today();
			},
			"reqd": 1
		},
		{
			"fieldname":"item_code",
			"label": __("Item Code"),
			"fieldtype": "Link",
			"options": "Item",
			"get_query": function() {
				return {
					filters: {
						"has_batch_no": 1
					}
				};
			}
		},
		{
			"fieldname":"warehouse",
			"label": __("Warehouse"),
			"fieldtype": "Link",
			"options": "Warehouse",
			"get_query": function() {
				let company = frappe.query_report.get_filter_value('company');
				return {
					filters: {
						"company": company
					}
				};
			}
		},
		{
			"fieldname":"batch_no",
			"label": __("Batch No"),
			"fieldtype": "Link",
			"options": "Batch",
			"get_query": function() {
				let item_code = frappe.query_report.get_filter_value('item_code');
				return {
					filters: {
						"item": item_code
					}
				};
			}
		},
	],
	"onload": function (report) {
		if (report.report_name !== "DANA COIL STOCK") return;

		const to_date = frappe.datetime.get_today();
		const from_date = `${Number(to_date.slice(0, 4)) - 2}-01-01`;
		// Preserve saved filters only when Frappe would normally apply the report defaults.
		const use_defaults = report.filters.every(
			(f) => f.value === f.default || (!f.value && !f.default)
		);
		if (use_defaults && !report.prepared_report_name) {
			const saved = JSON.parse(report.report_doc.json || "{}").filters;
			if (saved) {
				report.set_filters({ ...saved, from_date, to_date });
				return;
			}
		}
		if (!report.get_filter_value("from_date")) report.get_filter("from_date").set_input(from_date);
		if (!report.get_filter_value("to_date")) report.get_filter("to_date").set_input(to_date);
	},
	"formatter": function (value, row, column, data, default_formatter) {
		if (column.fieldname === "batch" && data?.batch) {
			value = frappe.utils.escape_html(data.batch);
			const batch = JSON.stringify(encodeURIComponent(data.batch));
			column.link_onclick = "frappe.query_reports['Batch-Wise Balance History New'].set_batch_route_to_stock_ledger(" + batch + ")";
		}

		value = default_formatter(value, row, column, data);
		return value;
	},
	"set_batch_route_to_stock_ledger": function (batch) {
		frappe.route_options = {
			"batch_no": decodeURIComponent(batch)
		};

		frappe.set_route("query-report", "Stock Ledger");
	}
}
