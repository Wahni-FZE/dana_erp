frappe.listview_settings['Additional Salary'] = { refresh:function(listview) {
    listview.page.add_menu_item(__("set additional salary"), function() {
        console.log("working");
    frappe.call({
    method: "dana.api.set_overtime_data",
    });
    });
    }
    }