app_name = "erpnext_nextcloud"
app_title = "ERPNext Nextcloud"
app_publisher = "Agile Shift"
app_description = "Frappe & ERPNext Integrations with Nextcloud Contacts"
app_email = "contacto@gruporeal.org"
app_license = "MIT"


override_doctype_class = {
	"Contact": "erpnext_nextcloud.erpnext_nextcloud.custom.contact.SyncedContact",
	"Customer": "erpnext_nextcloud.erpnext_nextcloud.custom.customer.SyncedCustomer",
}
