from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import frappe
from frappe import _
from frappe.utils.synchronization import filelock

from ...cards import build_cards, refresh_local_cards
from ...vdirsyncer import get_vdirsyncer_address_book_path, get_vdirsyncer_path, run_vdirsyncer

LOCK = "nextcloud_contacts"
COLLECTION = "frappe_and_nextcloud/contacts"


def _settings(*, require_enabled=False):
    settings = frappe.get_doc("Nextcloud Settings")
    settings.check_permission("write")
    if require_enabled and not settings.enable:
        frappe.throw(_("Enable Nextcloud Settings before syncing contacts."))
    return settings


@frappe.whitelist(methods=["POST"])
def sync():
    return _queue_sync(force=False)


@frappe.whitelist(methods=["POST"])
def force_delete():
    return _queue_sync(force=True)


def _queue_sync(*, force):
    _settings(require_enabled=True)
    task_id = frappe.generate_hash(length=20)
    job = frappe.enqueue(
        sync_contacts,
        queue="long",
        job_id=LOCK,
        deduplicate=True,
        timeout=1500,
        force=force,
        task_id=task_id,
    )
    if not job:
        frappe.throw(_("A contact sync is already queued or running."))
    # Desk waits for task_status_change before reporting the Server Action complete.
    frappe.response["task_id"] = task_id
    frappe.msgprint(_("Nextcloud contact sync queued."), alert=True)
    return {}


def sync_contacts(*, force, task_id):
    try:
        count = _sync(force=force)
    except Exception as error:
        message = (
            str(error) if isinstance(error, frappe.ValidationError) else _("Check the Error Log for details.")
        )
        frappe.msgprint(message, title=_("Nextcloud sync failed"), indicator="red", realtime=True)
        frappe.publish_realtime(
            "task_status_change",
            {"task_id": task_id, "status": "failure", "status_code": 500},
            user=frappe.session.user,
        )
        raise

    frappe.publish_realtime(
        "task_status_change",
        {"task_id": task_id, "status": "success", "message": {"count": count}},
        user=frappe.session.user,
    )
    return count


def _sync(*, force):
    settings = _settings(require_enabled=True)
    with filelock(LOCK, timeout=0):
        cards = build_cards(settings.carddav_org_field)
        if not cards and not force:
            frappe.throw(
                _("No Frappe contacts have a phone number or email. Sync stopped to protect Contacts.")
            )

        refresh_local_cards(cards)
        # Compare fresh snapshots. A deleted remote book must not look like an
        # instruction to empty Frappe, even when the previous sync had entries.
        with TemporaryDirectory(dir=get_vdirsyncer_path()) as directory:
            root = Path(directory)
            book = root / "contacts"
            book.mkdir()
            for filename, content in cards.items():
                (book / filename).write_bytes(content)

            config = root / "vdirsyncer.config"
            settings.write_config(config, root, root / "status")
            run_vdirsyncer("discover", "--no-list", config_path=config)
            # The first pass records remote-only UIDs. Read-only + revert
            # removes them on the second pass. Never continue after a failure.
            options = ("--force-delete",) if force else ()
            for _pass in range(2):
                run_vdirsyncer("sync", *options, COLLECTION, config_path=config, timeout=600)

    return len(cards)


@frappe.whitelist(methods=["POST"])
def discover():
    settings = _settings()
    with filelock(LOCK, timeout=0):
        settings.create_config_file()
        get_vdirsyncer_address_book_path()
        output = run_vdirsyncer("discover", "--no-list")
    frappe.msgprint(msg=f"<pre>{escape(output)}</pre>", title=_("Result"), is_minimizable=True, wide=True)
    return {}


@frappe.whitelist(methods=["POST"])
def create_vcards():
    settings = _settings()
    with filelock(LOCK, timeout=0):
        refresh_local_cards(build_cards(settings.carddav_org_field))
    return {}


@frappe.whitelist(methods=["POST"])
def delete_vcards():
    _settings()
    with filelock(LOCK, timeout=0):
        refresh_local_cards({})
    return {}


@frappe.whitelist(methods=["POST"])
def create_config_file():
    _settings().create_config_file()
    return {}
