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


def run_vdirsyncer(command, *options, config_path=None, timeout=VDIRSYNCER_TIMEOUT):
    executable = os.path.join(sys.exec_prefix, 'bin', 'vdirsyncer')
    args = [executable, '-c', str(config_path or get_vdirsyncer_config_file_path()), command, *options]

    if command == "sync":
        args[1:1] = ["--verbosity", "WARNING"]

    try:
        result = subprocess.run(
            args,
            input='',
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        frappe.throw(_('vdirsyncer timed out after {0} seconds.').format(timeout))
    except OSError as exc:
        frappe.throw(_('Could not start vdirsyncer: {0}').format(escape(str(exc))))

    output = result.stdout.strip()
    if result.returncode:
        message = _('vdirsyncer failed (exit code {0}).').format(result.returncode)
        if output:
            message += f'<pre>{escape(output[-2000:])}</pre>'
        frappe.throw(message, wide=True)

    return output
