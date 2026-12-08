# Copyright (c) 2021, Agile Shift and Contributors
# See license.txt

from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from erpnext_nextcloud.erpnext_nextcloud.vdirsyncer import get_vdirsyncer_config_file_path


class TestNextcloudSettings(UnitTestCase):
    def test_new_site_does_not_require_carddav_credentials(self):
        settings = frappe.new_doc("Nextcloud Settings")
        with patch.object(settings, "create_config_file") as create_config:
            settings.on_update()
            create_config.assert_not_called()

            settings.email = "pilot@example.invalid"
            settings.carddav_url = "https://example.invalid/carddav/"
            settings.on_update()
            create_config.assert_called_once_with()

    def test_config_path_uses_the_current_site(self):
        relative = Path("nextcloud-test.localhost/private/vdirsyncer/vdirsyncer.config")
        for path in (relative, relative.absolute()):
            with self.subTest(path=path), patch.object(frappe, "get_site_path", return_value=str(path)) as get_path:
                self.assertEqual(get_vdirsyncer_config_file_path(), str(relative.absolute()))
                get_path.assert_called_once_with("private", "vdirsyncer", "vdirsyncer.config")
