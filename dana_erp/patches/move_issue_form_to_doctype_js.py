from dana_erp.dana.client_script import retire_client_script

SHIPPED_SCRIPT = (
    "frappe.ui.form.on('Issue',{\n"
    "    refresh: function(frm) {\n"
    "    let issue=frm.doc.name;\n"
    "    console.log(issue);\n"
    "    frm.add_custom_button(__('Create Tasks from Template'), function() {\n"
    "        let d = new frappe.ui.Dialog({\n"
    "    title: 'Enter details',\n"
    "    fields: [\n"
    "        {\n"
    "            label: 'Project Template',\n"
    "            fieldname: 'project_template',\n"
    "            fieldtype: 'Link',\n"
    "            options: 'Project Template'\n"
    "        }\n"
    "    ],\n"
    "    primary_action_label: 'Submit',\n"
    "    primary_action(values) {\n"
    "            frappe.db.insert({\n"
    '        "doctype": "Project",\n'
    '        "project_name": frm.doc.name,\n'
    '        "project_template": values["project_template"],\n'
    '        "issue":issue,\n'
    "    }).then(function(doc) {\n"
    "        console.log(doc);\n"
    "        frappe.call({\n"
    '                    type: "GET",\n'
    '                    method: "dana.api.set_task_link",\n'
    "                    args: {\n"
    "                        name: frm.doc.name // list of items for material request\n"
    "                    }});\n"
    "    });\n"
    '        console.log(values["project_template"]);\n'
    "        d.hide();\n"
    "    }\n"
    "});\n"
    "\t    d.show();\n"
    "\t    \n"
    "\t   \n"
    "\t})\n"
    "    }\n"
    "});"
)


def execute():
    retire_client_script("Issue-Form", dt="Issue", script=SHIPPED_SCRIPT)
