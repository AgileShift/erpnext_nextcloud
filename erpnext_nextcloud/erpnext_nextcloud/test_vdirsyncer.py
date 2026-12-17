import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import frappe

from erpnext_nextcloud.erpnext_nextcloud import vdirsyncer
from erpnext_nextcloud.erpnext_nextcloud.doctype.nextcloud_settings import actions


def raise_validation_error(message, **kwargs):
    raise frappe.ValidationError(message)


class TestVdirsyncer(TestCase):
    def setUp(self):
        self.site = Path(self.enterContext(TemporaryDirectory(prefix="test site ")))
        self.config = self.site / "vdirsyncer.config"
        self.enterContext(
            patch.object(vdirsyncer, "get_vdirsyncer_config_file_path", return_value=str(self.config))
        )
        self.enterContext(patch.object(vdirsyncer, "_", side_effect=lambda text: text))
        self.msgprint = self.enterContext(patch.object(frappe, "msgprint"))
        self.enterContext(patch.object(frappe, "throw", new=raise_validation_error))

    def test_discover_and_sync_without_pty(self):
        for folder in ("status", "local/contacts", "local/other", "remote"):
            (self.site / folder).mkdir(parents=True)
        self.config.write_text(f"""
[general]
status_path = "{self.site}/status"
[pair test]
a = "local"
b = "remote"
collections = ["from a", "from b"]
[storage local]
type = "filesystem"
path = "{self.site}/local"
fileext = ".vcf"
[storage remote]
type = "filesystem"
path = "{self.site}/remote"
fileext = ".vcf"
""")
        card = "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:test\r\nFN:Test\r\nEND:VCARD\r\n"
        (self.site / "local/contacts/test.vcf").write_text(card)

        with patch("pty.fork", side_effect=AssertionError("PTY unavailable")):
            actions.discover()
            self.assertTrue((self.site / "remote/contacts").is_dir())
            self.assertTrue((self.site / "remote/other").is_dir())
            actions.sync()

        self.assertIn("UID:test", (self.site / "remote/contacts/test.vcf").read_text())

    def test_force_delete_is_explicit_and_sync_never_auto_confirms(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "")) as run:
            for action, args in (
                (actions.sync, ["sync"]),
                (actions.force_delete, ["sync", "--force-delete"]),
            ):
                with self.subTest(args=args):
                    action()
                    self.assertEqual(run.call_args.args[0][1:], ["-c", str(self.config), *args])
                    self.assertFalse(run.call_args.kwargs.get("shell"))
                    self.assertEqual(run.call_args.kwargs["input"], "")

    def test_failures_are_reported_instead_of_success(self):
        for failure, expected in (
            (FileNotFoundError("missing executable"), "missing executable"),
            (subprocess.TimeoutExpired("vdirsyncer", 90), "timed out"),
            (subprocess.CompletedProcess([], 1, "<error>"), "&lt;error&gt;"),
        ):
            with self.subTest(failure=failure), patch.object(subprocess, "run", side_effect=[failure]):
                with self.assertRaisesRegex(frappe.ValidationError, expected):
                    actions.sync()
                self.msgprint.assert_not_called()
