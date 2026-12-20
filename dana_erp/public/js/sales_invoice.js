if (
	!frappe.flags.dana_sales_invoice_form_registered &&
	!frappe.boot.dana_retained_client_scripts?.includes("Sales Invoice-Form")
) {
	function setPlaceOfSupply(frm) {
		if (!frm.doc.customer_address) return;
		frappe.db
			.get_value("Address", frm.doc.customer_address, ["country", "emirate"])
			.then(({ message }) => {
				frm.set_value(
					"d_place_of_supply",
					message.country === "United Arab Emirates" ? message.emirate : message.country
				);
			});
	}

	function batchState(row) {
		try {
			return JSON.parse(row.repack_info || "null") || {};
		} catch {
			// Legacy rows can contain free text. Only recognize the new receipt format.
			return {};
		}
	}

	function hasPostedBatch(row) {
		return ["posted", "review"].includes(batchState(row).dana_batch);
	}

	function showPendingTransfers(frm) {
		const messages = [];
		for (const row of frm.doc.items) {
			const state = batchState(row);
			if (state.dana_batch !== "review") continue;
			const links = ["Sales Invoice", "Purchase Invoice", "Stock Entry"]
				.filter((type) => state.links?.[type])
				.map((type) => __(type) + " " + frappe.utils.get_form_link(type, state.links[type], true));
			const reminder = state.review_price ? __("Check the agreed transfer price on both invoices.") : "";
			messages.push([__("Row {0}", [row.idx]), reminder, ...links].filter(Boolean).join(" · "));
		}
		if (messages.length) {
			messages.unshift(__("Review and save the linked drafts, then approve this invoice to submit them together."));
			frm.set_intro(messages.join("<br>"), "orange");
		}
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
		refresh(frm) {
			if (!frm.doctype_layout && frm.doc.docstatus === 0 && !frm.doc.__islocal) {
				showPendingTransfers(frm);
			}
			if (frm.doctype_layout || !frm.doc.amended_from || !frm.is_new()) return;
			// Frappe copies even no_copy fields on amendment. Never reuse a cancelled batch.
			const affected = frm.doc.items.filter(hasPostedBatch);
			if (!affected.length) return;
			for (const row of affected) {
				Object.assign(row, {
					batch_no: null,
					serial_and_batch_bundle: null,
					o_warehouse: null,
					repack_info: JSON.stringify({ dana_batch: "reselect" }),
				});
			}
			frm.refresh_field("items");
			frappe.msgprint(__("Please select fresh batches for the amended rows with cancelled transfers or repacks."));
		},
	});

	function applySelection(frm, row, selected) {
		if (!selected.length) {
			frappe.throw(__("Please select at least one batch."));
		}
		const destination = row.o_warehouse || row.warehouse || frm.doc.set_warehouse;
		for (const batch of selected) {
			const transfer = batch.company !== frm.doc.company;
			if (transfer && !destination) {
				frappe.throw(__("Select the receiving warehouse first."));
			}
			if (
				(transfer || batch.item_code !== row.item_code) &&
				(!frm.doc.update_stock || frm.doc.is_internal_customer || row.delivery_note)
			) {
				frappe.throw(__("Repack and inter-company selection require an external sale with Update Stock."));
			}
		}

		// Keep the first row's identity and copy its pricing, taxes, dimensions and references.
		const rows = selected.map((batch, index) =>
			index === 0 ? row : frappe.model.copy_doc(row, false, frm.doc, "items")
		);
		selected.forEach((batch, index) => {
			Object.assign(rows[index], {
				sales_order: row.sales_order,
				so_detail: row.so_detail,
				delivery_note: row.delivery_note,
				dn_detail: row.dn_detail,
				o_warehouse: destination,
				warehouse: batch.company === frm.doc.company ? batch.warehouse : destination,
				qty: batch.qty,
				stock_qty: batch.qty * row.conversion_factor,
				batch_no: batch.batch_no,
				use_serial_batch_fields: 1,
				repack_info: JSON.stringify({
					dana_batch: "select",
					item_code: row.item_code,
					batch_no: batch.batch_no,
					warehouse: batch.warehouse,
				}),
			});
		});
		frm.dirty();
		frm.refresh_field("items");
		frm.cscript.calculate_taxes_and_totals();
	}

	function showBatches(frm, row, batches) {
		const data = batches.map((batch) => ({
			...batch,
			qty: batch.qty / row.conversion_factor,
		}));
		const dialog = new frappe.ui.Dialog({
			title: __("Select Batch"),
			size: "large",
			fields: [
				{
					fieldtype: "Data",
					fieldname: "search",
					label: __("Search Batch No"),
					description: __("Saving posts repacks and internal invoices. If the transfer price or totals need review, the linked documents stay in draft. Removing a row and saving reverses its linked documents."),
					change() {
						const query = (dialog.get_value("search") || "").toLowerCase();
						const table = dialog.get_field("batches");
						table.df.data = data.filter((batch) => batch.batch_no.toLowerCase().includes(query));
						table.grid.grid_pagination.go_to_page(1);
						table.refresh();
					},
				},
				{
					fieldtype: "Table",
					fieldname: "batches",
					cannot_add_rows: true,
					cannot_delete_rows: true,
					in_place_edit: true,
					data,
					fields: [
						{ fieldname: "batch_no", label: __("Batch No"), fieldtype: "Data" },
						{ fieldname: "item_code", label: __("Item"), fieldtype: "Data" },
						{ fieldname: "qty", label: __("Qty ({0})", [row.uom]), fieldtype: "Float" },
						{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Data" },
						{ fieldname: "company", label: __("Company"), fieldtype: "Data" },
					].map((field) => ({ ...field, read_only: 1, in_list_view: 1, columns: 2 })),
				},
			],
			primary_action_label: __("Select"),
			primary_action() {
				applySelection(frm, row, data.filter((batch) => batch.__checked));
				dialog.hide();
			},
		});
		dialog.show();
	}

	frappe.ui.form.on("Sales Invoice Item", {
		select_batch(frm, cdt, cdn) {
			if (frm.doctype_layout || frm.doc.docstatus !== 0) return;
			const row = frm.doc.items.find((item) => item.name === cdn);
			if (!row) return;
			if (!frm.doc.company || !row.item_code || !(row.conversion_factor > 0)) {
				frappe.throw(__("Select the company, item and UOM before choosing a batch."));
			}
			if (frm.doc.is_return || row.serial_and_batch_bundle || row.serial_no) {
				frappe.throw(__("Use the standard ERPNext selector for returns, serial numbers or existing bundles."));
			}
			if (hasPostedBatch(row)) {
				frappe.throw(__("Remove this row and save before replacing its posted batch."));
			}

			frappe.call({
				method: "dana_erp.sales_invoice.get_batch_no_and_qty",
				args: { item_code: row.item_code },
				freeze: true,
				callback: ({ message }) => {
					if (!message?.length) {
						frappe.msgprint(__("No eligible batches with available stock."));
						return;
					}
					showBatches(frm, row, message);
				},
			});
		},
	});
	frappe.flags.dana_sales_invoice_form_registered = true;
}
