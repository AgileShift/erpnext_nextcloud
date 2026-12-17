"""Build the Contacts address book from Frappe, independent of previously synced files."""

from datetime import UTC
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import frappe
import vobject
from frappe import _
from frappe.utils import get_datetime, get_system_timezone
from vdirsyncer.utils import atomic_write

from .vdirsyncer import get_vdirsyncer_address_book_path


def eligible(contact):
    return any((row.phone or "").strip() for row in contact.phone_nos) or any(
        (row.email_id or "").strip() for row in contact.email_ids
    )


def card_filename(uid):
    if not uid or Path(uid).name != uid or any(c in uid for c in "\r\n\\\0"):
        frappe.throw(_("Invalid Nextcloud Contact ID."))
    return f"{uid}.vcf"


def serialize_card(contact, organization, customer_group):
    card = vobject.vCard()
    card.add("uid").value = contact.nextcloud_contact_id
    card.add("n").value = vobject.vcard.Name(
        given=contact.first_name or "", family=contact.last_name or "", additional=contact.middle_name or ""
    )
    card.add("fn").value = contact.full_name or contact.name
    for row in contact.phone_nos:
        if phone := (row.phone or "").strip():
            tel = card.add("tel")
            tel.value = phone
            if row.is_primary_mobile_no:
                tel.type_param = "mobile"
    for row in contact.email_ids:
        if email := (row.email_id or "").strip():
            card.add("email").value = email
    if customer_group:
        card.add("categories").value = [customer_group]
    if organization:
        card.add("org").value = [organization]

    modified = get_datetime(contact.modified).replace(tzinfo=ZoneInfo(get_system_timezone()))
    card.add("rev").value = modified.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return card.serialize().encode("utf-8")


def write_card(path, content):
    if path.is_file() and not path.is_symlink() and path.read_bytes() == content:
        return
    with atomic_write(str(path), overwrite=True) as file:
        file.write(content)


def update_local_card(uid, content):
    path = Path(get_vdirsyncer_address_book_path()) / card_filename(uid)
    if content is None:
        path.unlink(missing_ok=True)
    else:
        write_card(path, content)


def build_cards(organization):
    """Validate the entire export before replacing files or contacting Nextcloud."""
    contacts = frappe.get_all(
        "Contact",
        fields=[
            "name",
            "full_name",
            "first_name",
            "middle_name",
            "last_name",
            "modified",
            "nextcloud_contact_id",
            {"phone_nos": ["phone", "is_primary_mobile_no"]},
            {"email_ids": ["email_id"]},
            {"links": ["link_doctype", "link_name"]},
        ],
        order_by="name",
    )
    customers = {
        contact.name: next(
            (link.link_name for link in contact.links if link.link_doctype == "Customer"), None
        )
        for contact in contacts
    }
    names = set(customers.values()) - {None}
    groups = (
        dict(
            frappe.get_all(
                "Customer",
                filters={"name": ["in", list(names)]},
                fields=["name", "customer_group"],
                as_list=True,
            )
        )
        if names
        else {}
    )

    cards = {}
    new_ids = {}
    for contact in contacts:
        if not eligible(contact):
            continue
        if not contact.nextcloud_contact_id:
            contact.nextcloud_contact_id = str(uuid4())
            new_ids[contact.name] = {"nextcloud_contact_id": contact.nextcloud_contact_id}
        filename = card_filename(contact.nextcloud_contact_id)
        if filename in cards:
            frappe.throw(_("Two contacts share the same Nextcloud Contact ID. Sync stopped."))
        cards[filename] = serialize_card(contact, organization, groups.get(customers[contact.name]))

    if new_ids:
        frappe.db.bulk_update("Contact", new_ids, update_modified=False)
        # Keep UIDs stable even if a subsequent CardDAV request fails after a partial upload.
        frappe.db.commit()
    return cards


def refresh_local_cards(cards):
    folder = Path(get_vdirsyncer_address_book_path())
    for filename, content in cards.items():
        write_card(folder / filename, content)
    for path in folder.glob("*.vcf"):
        if path.name not in cards:
            path.unlink()
