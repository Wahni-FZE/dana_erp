frappe.router.on("change", () => {
	const [page, report] = frappe.get_route();
	if (page !== "query-report" || report !== "DANA FINISHED GOODS STOCK") return;

	// QueryReport consumes these options on load. Leave shared Stock Balance settings alone.
	const filters = frappe.route_options;
	if (!filters || filters.prepared_report_name) return;

	filters.from_date ??= "2021-01-01";
	filters.to_date ??= frappe.datetime.get_today();
});
