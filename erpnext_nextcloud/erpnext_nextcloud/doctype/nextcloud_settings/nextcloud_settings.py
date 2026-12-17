from json import dumps

from frappe.model.document import Document
from vdirsyncer.utils import atomic_write

from ...vdirsyncer import (
    get_vdirsyncer_config_file_path,
    get_vdirsyncer_status_path,
    get_vdirsyncer_storage_path,
)


class NextcloudSettings(Document):
    def on_update(self):
        # Frappe saves empty Singles when installing an app on a new site.
        if self.enable or self.email or self.carddav_url:
            self.create_config_file()

    def create_config_file(self):
        self.write_config(
            get_vdirsyncer_config_file_path(), get_vdirsyncer_storage_path(), get_vdirsyncer_status_path()
        )

    def write_config(self, path, storage, status):
        config = f"""[general]
status_path = {dumps(str(status))}

[pair frappe_and_nextcloud]
a = "contacts_in_frappe"
b = "contacts_in_nextcloud"
collections = ["contacts"]
conflict_resolution = "a wins"
partial_sync = "revert"
implicit = "create"

[storage contacts_in_frappe]
type = "filesystem"
path = {dumps(str(storage))}
fileext = ".vcf"
read_only = true

[storage contacts_in_nextcloud]
type = "carddav"
username = {dumps(self.email)}
password = {dumps(self.get_password())}
url = {dumps(self.carddav_url)}
"""
        with atomic_write(str(path), overwrite=True) as file:
            file.write(config.encode("utf-8"))
