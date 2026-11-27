# Dana ERP

Customizations for Frappe and ERPNext 15. This app combines the Dana manufacturing and ERP customizations with the Dana Group stock interface. It keeps the Dana and Dana Group module names.

The original Dana code was published by Fafadia Tech. The Dana Group stock interface was published by Muhammad Zubair. Both apps were licensed under MIT.

For a fresh ERPNext 15 site, add Frappe HR from its version-15 branch and install hrms on the site. Get this app from version-15, then run `bench --site SITE install-app dana_erp`.

On an existing site, transfer the two existing modules and app registration before retiring the old apps. A normal uninstall of either old app can drop its tables.
