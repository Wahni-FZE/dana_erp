if (
	!frappe.flags.dana_issue_form_registered &&
	!frappe.boot.dana_retained_client_scripts?.includes("Issue-Form")
) {
	frappe.ui.form.on("Issue", {
		refresh(frm) {
			if (frm.doctype_layout) return;

			frm.add_custom_button(__("Create Tasks from Template"), () => {
				const dialog = new frappe.ui.Dialog({
					title: __("Enter details"),
					fields: [
						{
							label: __("Project Template"),
							fieldname: "project_template",
							fieldtype: "Link",
							options: "Project Template",
							reqd: 1,
						},
					],
					primary_action_label: __("Submit"),
					primary_action({ project_template }) {
						frappe.db.insert({
							doctype: "Project",
							project_name: frm.doc.name,
							project_template,
							issue: frm.doc.name,
						}).then(() => {
							frappe.call({
								type: "GET",
								method: "dana.api.set_task_link",
								args: { name: frm.doc.name },
							});
						});
						dialog.hide();
					},
				});
				dialog.show();
			});
		},
	});
	frappe.flags.dana_issue_form_registered = true;
}
