from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe
import vobject

from . import cards
from .custom.contact import SyncedContact


def contact(uid, *, phone=None, email=None):
    return frappe._dict(
        name="Test Contact",
        first_name="Test",
        full_name="Test Contact",
        modified=datetime(2026, 1, 1),
        nextcloud_contact_id=uid,
        phone_nos=[frappe._dict(phone=phone, is_primary_mobile_no=1)],
        email_ids=[frappe._dict(email_id=email)],
        links=[],
    )


class TestCards(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.object(cards, "get_vdirsyncer_address_book_path", return_value=str(self.folder))
        )
        self.enterContext(patch.object(cards, "get_system_timezone", return_value="UTC"))
        self.db = self.enterContext(patch.object(frappe, "db", new=Mock()))

    def test_only_nonblank_phone_or_email_qualifies(self):
        rows = [
            contact("first", phone="123"),
            contact("second", email="a@example.invalid"),
            contact("old", email="  "),
        ]
        with patch.object(frappe, "get_all", return_value=rows):
            exported = cards.build_cards("Test Org")
        self.assertEqual(set(exported), {"first.vcf", "second.vcf"})
        first = vobject.readOne(exported["first.vcf"].decode())
        self.assertEqual(first.tel.value, "123")
        self.assertEqual(first.uid.value, "first")
        self.assertFalse(hasattr(first, "email"))
        self.assertIn(b"EMAIL:a@example.invalid", exported["second.vcf"])
        self.db.bulk_update.assert_not_called()

    def test_missing_uid_is_saved_before_publication(self):
        row = contact(None, phone="123")
        with patch.object(frappe, "get_all", return_value=[row]):
            exported = cards.build_cards(None)
        self.assertIn(f"{row.nextcloud_contact_id}.vcf", exported)
        self.db.bulk_update.assert_called_once_with(
            "Contact", {row.name: {"nextcloud_contact_id": row.nextcloud_contact_id}}, update_modified=False
        )
        self.db.commit.assert_called_once()

    def test_duplicate_and_unsafe_ids_stop_the_export(self):
        with (
            patch.object(cards, "_", side_effect=lambda text: text),
            patch.object(frappe, "throw", side_effect=frappe.ValidationError),
        ):
            for uid in ("same", "../escape"):
                rows = [contact("same", phone="123"), contact(uid, phone="456")]
                with self.subTest(uid=uid), patch.object(frappe, "get_all", return_value=rows):
                    with self.assertRaises(frappe.ValidationError):
                        cards.build_cards(None)
        self.db.bulk_update.assert_not_called()

    def test_removal_waits_for_commit_on_delete_or_loss_of_last_contact_method(self):
        path = self.folder / "old.vcf"
        for hook in (SyncedContact.on_update, SyncedContact.after_delete):
            with self.subTest(hook=hook):
                path.write_bytes(b"previous")
                hook(contact("old"))
                self.assertTrue(path.exists())
                callback = self.db.after_commit.add.call_args.args[0]
                callback()
                self.assertFalse(path.exists())
