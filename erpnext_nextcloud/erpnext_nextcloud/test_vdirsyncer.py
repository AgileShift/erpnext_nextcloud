import subprocess
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from . import cards, vdirsyncer
from .doctype.nextcloud_settings import actions
from .doctype.nextcloud_settings.nextcloud_settings import NextcloudSettings


def raise_validation_error(message, **kwargs):
    raise frappe.ValidationError(message)


def vcard(uid, name):
    return f"BEGIN:VCARD\r\nVERSION:3.0\r\nUID:{uid}\r\nFN:{name}\r\nEND:VCARD\r\n".encode()


class TestVdirsyncer(TestCase):
    def setUp(self):
        self.site = Path(self.enterContext(TemporaryDirectory(prefix="test site ")))
        self.remote = self.site / "remote"
        self.remote.mkdir()
        self.book = self.remote / "contacts"
        self.source = {"one.vcf": vcard("one", "Original")}
        self.settings = Mock(enable=1, email="user@example.invalid", carddav_url="https://example.invalid/")
        self.settings.get_password.return_value = 'fake"password'
        self.settings.write_config.side_effect = self.write_config
        self.settings.create_config_file = NextcloudSettings.create_config_file.__get__(self.settings)
        self.enterContext(patch.object(frappe, "get_doc", return_value=self.settings))
        self.enterContext(
            patch.object(frappe, "get_site_path", side_effect=lambda *parts: str(self.site.joinpath(*parts)))
        )
        self.enterContext(
            patch.object(
                frappe,
                "create_folder",
                side_effect=lambda p, **kw: Path(p).mkdir(parents=True, exist_ok=True),
            )
        )
        self.enterContext(patch.object(actions, "filelock", side_effect=lambda *args, **kw: nullcontext()))
        self.enterContext(patch.object(actions, "build_cards", return_value=self.source))
        for module in (actions, vdirsyncer, cards):
            self.enterContext(patch.object(module, "_", side_effect=lambda text: text))
        self.msgprint = self.enterContext(patch.object(frappe, "msgprint"))
        self.enterContext(patch.object(frappe, "throw", new=raise_validation_error))

    def write_config(self, path, storage, status):
        # Keep the production pair and replace only the CardDAV endpoint.
        NextcloudSettings.write_config(self.settings, path, storage, status)
        path = Path(path)
        config, remote = path.read_text().split("[storage contacts_in_nextcloud]")
        self.assertIn('type = "carddav"', remote)
        path.write_text(
            config
            + f'[storage contacts_in_nextcloud]\ntype = "filesystem"\npath = "{self.remote}"\nfileext = ".vcf"\n'
        )

    def test_one_way_sync_without_pty(self):
        other = self.remote / "z-app-generated--contactsinteraction--recent"
        other.mkdir()
        untouched = other / "other.vcf"
        untouched.write_bytes(vcard("other", "Other"))
        self.source["two.vcf"] = vcard("two", "Second")
        with patch("pty.fork", side_effect=AssertionError("PTY unavailable")):
            actions.discover()
            self.assertTrue(self.book.is_dir())
            actions._sync(force=False)
        self.assertEqual((self.book / "one.vcf").read_bytes(), self.source["one.vcf"])

        (self.book / "one.vcf").unlink()
        (self.book / "two.vcf").write_bytes(vcard("two", "Remote edit"))
        (self.book / "extra.vcf").write_bytes(vcard("extra", "Remote only"))
        actions.delete_vcards()
        actions._sync(force=False)
        self.assertEqual({p.name: p.read_bytes() for p in self.book.iterdir()}, self.source)

        del self.source["two.vcf"]
        self.source["one.vcf"] = vcard("one", "Updated")
        actions._sync(force=False)
        self.assertEqual({p.name: p.read_bytes() for p in self.book.iterdir()}, self.source)
        self.assertFalse((Path(vdirsyncer.get_vdirsyncer_address_book_path()) / "two.vcf").exists())
        (self.book / "one.vcf").unlink()
        actions._sync(force=False)
        self.assertEqual((self.book / "one.vcf").read_bytes(), self.source["one.vcf"])
        self.assertEqual(untouched.read_bytes(), vcard("other", "Other"))

    def test_empty_source_requires_explicit_force_delete(self):
        self.source.clear()
        self.book.mkdir()
        remote = self.book / "one.vcf"
        remote.write_bytes(vcard("one", "Original"))
        with self.assertRaises(frappe.ValidationError):
            actions._sync(force=False)
        self.assertTrue(remote.exists())
        actions._sync(force=True)
        self.assertFalse(remote.exists())

    def test_failures_stop_before_next_pass_and_remove_temporary_files(self):
        for failure, expected in (
            (FileNotFoundError("missing executable"), "missing executable"),
            (subprocess.TimeoutExpired("vdirsyncer", 600), "timed out"),
            (subprocess.CompletedProcess([], 1, "<error>"), "&lt;error&gt;"),
        ):
            with (
                self.subTest(failure=failure),
                patch.object(
                    subprocess, "run", side_effect=[subprocess.CompletedProcess([], 0, ""), failure]
                ) as run,
            ):
                with self.assertRaisesRegex(frappe.ValidationError, expected):
                    actions._sync(force=False)
                self.assertEqual(run.call_count, 2)
                args = run.call_args.args[0]
                self.assertEqual(args[-2:], ["sync", "frappe_and_nextcloud/contacts"])
                self.assertFalse(Path(args[args.index("-c") + 1]).exists())
                self.assertFalse(run.call_args.kwargs.get("shell"))
                self.assertEqual(run.call_args.kwargs["input"], "")
                self.msgprint.assert_not_called()

    def test_actions_require_settings_write_permission(self):
        self.settings.check_permission.side_effect = frappe.PermissionError
        for action in (
            actions.sync,
            actions.force_delete,
            actions.discover,
            actions.create_vcards,
            actions.delete_vcards,
            actions.create_config_file,
        ):
            with self.subTest(action=action), self.assertRaises(frappe.PermissionError):
                action()
            self.settings.check_permission.assert_called_with("write")

    def test_disabled_sync_never_queues_deletions(self):
        self.settings.enable = 0
        with patch.object(frappe, "enqueue") as enqueue, self.assertRaises(frappe.ValidationError):
            actions.force_delete()
        enqueue.assert_not_called()

    def test_sync_queues_a_single_job_and_keeps_force_explicit(self):
        for action, force in ((actions.sync, False), (actions.force_delete, True)):
            with (
                self.subTest(force=force),
                patch.object(frappe, "enqueue") as enqueue,
                patch.object(frappe, "response", new={}),
            ):
                action()
                enqueue.assert_called_once()
                self.assertIs(enqueue.call_args.args[0], actions.sync_contacts)
                options = enqueue.call_args.kwargs
                self.assertEqual(options["queue"], "long")
                self.assertTrue(options["deduplicate"])
                self.assertIs(options["force"], force)
                self.assertEqual(options["task_id"], frappe.response["task_id"])
