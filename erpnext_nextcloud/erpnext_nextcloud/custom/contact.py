from functools import partial
from uuid import uuid4

import frappe
from frappe.contacts.doctype.contact.contact import Contact

from ..cards import eligible, serialize_card, update_local_card


class SyncedContact(Contact):
    def before_insert(self):
        customer_link = self.get_link_for("Customer")
        if customer_link:
            self.set_names(full_name=frappe.get_value("Customer", customer_link, "customer_name"))

        # Duplicating a Contact must not let the copy overwrite the original vCard.
        if self.nextcloud_contact_id and frappe.db.exists(
            "Contact", {"nextcloud_contact_id": self.nextcloud_contact_id}
        ):
            self.nextcloud_contact_id = None

    def before_save(self):
        if eligible(self) and not self.nextcloud_contact_id:
            self.nextcloud_contact_id = str(uuid4())

    def on_update(self):
        if not self.nextcloud_contact_id:
            return

        content = None
        if eligible(self):
            customer = self.get_link_for("Customer")
            group = frappe.get_value("Customer", customer, "customer_group") if customer else None
            organization = frappe.db.get_single_value("Nextcloud Settings", "carddav_org_field", cache=True)
            content = serialize_card(self, organization, group)

        frappe.db.after_commit.add(partial(update_local_card, self.nextcloud_contact_id, content))

    def after_delete(self):
        if self.nextcloud_contact_id:
            frappe.db.after_commit.add(partial(update_local_card, self.nextcloud_contact_id, None))

    def set_names(self, full_name):
        self.first_name, _, self.last_name = full_name.partition(" ")
