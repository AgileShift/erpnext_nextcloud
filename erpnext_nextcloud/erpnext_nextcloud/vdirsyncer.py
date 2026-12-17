import os
import subprocess
import sys
from html import escape

import frappe
from frappe import _

VDIRSYNCER_TIMEOUT = 90


def get_vdirsyncer_path(*path, is_folder=True):
    folder_path = os.path.abspath(frappe.get_site_path('private', 'vdirsyncer', *path))

    if is_folder:
        frappe.create_folder(folder_path, with_init=False)  # Create Directory (if not exists)

    return folder_path


def get_vdirsyncer_status_path():
    return get_vdirsyncer_path('status', is_folder=True)


def get_vdirsyncer_storage_path(*path):
    return get_vdirsyncer_path('address_books', *path, is_folder=True)


def get_vdirsyncer_address_book_path(address_book='contacts'):
    return get_vdirsyncer_storage_path(address_book)


def get_vdirsyncer_config_file_path():
    return get_vdirsyncer_path('vdirsyncer.config', is_folder=False)


def run_vdirsyncer(command, *options):
    executable = os.path.join(sys.exec_prefix, 'bin', 'vdirsyncer')
    args = [executable, '-c', get_vdirsyncer_config_file_path(), command, *options]

    # Discovery can prompt once per missing collection. Give sync only EOF.
    answers = 'y\n' * 1024 if command == 'discover' else ''
    try:
        result = subprocess.run(
            args,
            input=answers,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding='utf-8',
            errors='replace',
            timeout=VDIRSYNCER_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        frappe.throw(_('vdirsyncer timed out after {0} seconds.').format(VDIRSYNCER_TIMEOUT))
    except OSError as exc:
        frappe.throw(_('Could not start vdirsyncer: {0}').format(escape(str(exc))))

    output = escape(result.stdout.strip())
    if result.returncode:
        message = _('vdirsyncer failed (exit code {0}).').format(result.returncode)
        if output:
            message += '<pre>{}</pre>'.format(output)
        frappe.throw(message, wide=True)

    frappe.msgprint(
        msg='<pre>{}</pre>'.format(output) if output else _('vdirsyncer completed successfully.'),
        title=_('Result'), is_minimizable=True, wide=True
    )
