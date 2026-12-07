if (
	!frappe.flags.dana_sales_invoice_form_registered &&
	!frappe.boot.dana_retained_client_scripts?.includes("Sales Invoice-Form")
) {
	const hasTally = Boolean(frappe.boot.versions?.erpnext_tally);
	const selectBatch = "select_batch";

	function setPlaceOfSupply(frm) {
		frappe.db
			.get_value("Address", frm.doc.customer_address, ["country", "emirate"])
			.then(({ message }) => {
				frm.set_value(
					"d_place_of_supply",
					message.country === "United Arab Emirates" ? message.emirate : message.country
				);
			});
	}

	frappe.ui.form.on("Sales Invoice", {
		setup(frm) {
			if (frm.doctype_layout) return;
			if (frm.doc.docstatus !== 1 && frm.doc.customer_address) {
				setPlaceOfSupply(frm);
			}
		},
		customer_address(frm) {
			if (frm.doctype_layout) return;
			setPlaceOfSupply(frm);
		},
		after_save(frm) {
			if (frm.doctype_layout) return;
			frappe.call({
				method: "dana.validations.number_in_words",
				args: { num: frm.doc.total_taxes_and_charges },
				callback: ({ message }) => {
					frappe.db.set_value(
						"Sales Invoice",
						frm.doc.name,
						"total_tax_in_words",
						message
					);
				},
			});
		},
		refresh(frm) {
			if (frm.doctype_layout) return;
			const grid = frm.fields_dict.items?.grid;
			if (!hasTally && grid?.get_docfield(selectBatch)) {
				grid.set_column_disp_in_list_view(selectBatch, false);
			}
			if (!hasTally || frm.doc.docstatus !== 1) return;

			frm.add_custom_button(__("Tally Export"), () => {
				frappe.show_progress(__("Loading.."), __("Please wait"));
				const url = frappe.urllib.get_full_url(
					"/api/method/erpnext_tally.erpnext_tally.api.export_tally_xml?doc_no=" +
						encodeURIComponent(frm.doc.name)
				);
				$.ajax({
					url,
					type: "GET",
					success(result) {
						if (jQuery.isEmptyObject(result)) {
							frappe.msgprint(__("No Records for these settings."));
						} else {
							window.location = url;
						}
					},
					complete() {
						frappe.hide_progress();
					},
					error(e) {
						frappe.msgprint(__(e.responseJSON.exception));
					},
				});
			});
		},
	});

	frappe.ui.form.on("Sales Invoice Item", {
		form_render(frm, cdt, cdn) {
			if (frm.doctype_layout || hasTally) return;
			const row = frm.fields_dict.items?.grid?.get_row(cdn);
			if (row?.grid_form?.fields_dict[selectBatch]) {
				row.toggle_display(selectBatch, false);
			}
		},
		select_batch(frm, cdt, cdn) {
			if (frm.doctype_layout || !hasTally) return;
			const clickedRowData = locals[cdt][cdn];
			frappe.call({
				method: "erpnext_tally.erpnext_tally.api.get_batch_no_and_qty",
				args: {
					item_code: clickedRowData.item_code,
				},
				callback: function (r) {
					if (r.message) {
						const tableData = r.message.map(function (i) {
							i.qty = i.qty / clickedRowData.conversion_factor;
							i.uom = clickedRowData.uom;
							return i;
						});
						const html = `
					<div>
						<div style="display: flex; justify-content: space-between; align-items: center;">
							<p style="margin: 0;fonxt-size:14px; font-weight:bold">${__("Item Code")}: ${
							clickedRowData.item_code || ""
						}</p>
						</div>
						<div style="margin-top: 15px;"></div>
					</div>
					`;

						const dialog = new frappe.ui.Dialog({
							title: __("Select Batch"),
							fields: [
								{
									fieldtype: "HTML",
									fieldname: "html",
									options: html,
								},
								{
									fieldtype: "Data",
									fieldname: "batch_query",
									label: __("Search Batch No"),
									change: function () {
										var text = dialog.get_field("batch_query").value;
										dialog.get_field("item_details_table").df.data =
											tableData.filter(function (i) {
												return i.batch_no.includes(text);
											});
										dialog.get_field("item_details_table").refresh();
									},
								},
								{
									fieldtype: "Table",
									fieldname: "item_details_table",
									label: __("Item Details"),
									data: tableData,
									fields: [
										{
											fieldtype: "Data",
											fieldname: "batch_no",
											label: __("Batch No"),
											read_only: 1,
											in_list_view: true,
										},
										{
											fieldtype: "Link",
											fieldname: "item_code",
											options: "Item",
											label: __("Item Name"),
											read_only: 1,
											in_list_view: true,
										},
										{
											fieldtype: "Float",
											fieldname: "qty",
											label: __("Qty"),
											read_only: 1,
											in_list_view: true,
										},
										{
											fieldtype: "Link",
											fieldname: "warehouse",
											options: "Warehouse",
											label: __("Warehouse"),
											read_only: 1,
											in_list_view: true,
										},
									],
								},
							],
							primary_action: function () {
								const values = dialog.get_values();
								var selected_data = values.item_details_table.filter(
									(x) => x.__checked == 1
								);
								if (selected_data.length > 0) {
									frm.doc.items = frm.doc.items.filter(
										(item) => item.name !== cdn
									);
									selected_data.forEach((item) => {
										var new_item = {
											warehouse: item.warehouse,
											item_code: clickedRowData.item_code,
											item_name: clickedRowData.item_name,
											stock_uom: clickedRowData.stock_uom,
											item_group: clickedRowData.item_group,
											description: clickedRowData.description,
											expense_account: clickedRowData.expense_account,
											income_account: clickedRowData.income_account,
											uom: clickedRowData.uom,
											qty: item.qty,
											actual_qty: item.qty,
											price_list_rate: clickedRowData.price_list_rate,
											base_price_list_rate:
												clickedRowData.base_price_list_rate,
											item_tax_template: clickedRowData.item_tax_template,
											rate: clickedRowData.rate,
											base_rate: clickedRowData.base_rate,
											net_rate: clickedRowData.net_rate,
											batch_no: item.batch_no,
											conversion_factor: clickedRowData.conversion_factor,
											sales_order: clickedRowData.sales_order,
											so_detail: clickedRowData.so_detail,
											cost_center: clickedRowData.cost_center,
											o_warehouse: clickedRowData.warehouse,
										};

										if (item.item_code != clickedRowData.item_code) {
											new_item.repack_info = JSON.stringify({
												batch_id: item.batch_id,
												doc_name: item.batch_no,
												from_item: item.item_code,
												to_item: clickedRowData.item_code,
												old_qty: item.qty,
												new_qty: item.qty,
												uom: clickedRowData.uom,
												warehouse: item.warehouse,
											});
										}
										frm.add_child("items", new_item);
									});
								} else {
									frappe.msgprint(__("Please select the batches from the list"));
									return;
								}

								dialog.hide();
								frm.refresh_field("items");
							},
							primary_action_label: __("Submit"),
							size: "large",
						});

						dialog.show();
					}
				},
			});
		},
	});
	frappe.flags.dana_sales_invoice_form_registered = true;
}
