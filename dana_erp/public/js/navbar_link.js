(function () {
    function addStockEntryLink() {
        if (!frappe.boot?.user?.roles?.includes("v3") || document.getElementById("stock-entry-link")) {
            return;
        }

        const sidebar = document.querySelector(".body-sidebar-bottom");
        if (!sidebar) {
            return;
        }

        const link = document.createElement("a");
        link.id = "stock-entry-link";
        link.href = "/stock_entry";
        link.className = "btn btn-default btn-sm w-100";
        link.textContent = __("Stock Entry");
        sidebar.prepend(link);
    }

    window.addEventListener("load", addStockEntryLink);
    $(document).on("page-change", addStockEntryLink);
})();
