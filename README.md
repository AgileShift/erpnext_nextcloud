# ERPNext & Nextcloud

Frappe is the source of truth for the Nextcloud **Contacts** address book (`contacts`). Only Frappe contacts with at least one nonblank phone number or email address qualify. The app matches vCards by **Nextcloud Contact ID** (UID). It leaves all other address books, including **Recently contacted**, untouched.

## Sync rules

**Sync removes contacts that exist only in Nextcloud Contacts.** Before the first sync, export that address book and add any contacts you want to keep to Frappe.

| Change | Result after the next successful Sync |
| --- | --- |
| Create a qualifying contact in Frappe | The contact appears in Nextcloud. |
| Edit a contact in Frappe | Nextcloud receives the updated vCard. |
| Delete a contact in Frappe | Frappe removes its local vCard after commit. Sync removes the remote copy. |
| Remove the last phone number and email address | The contact stays in Frappe. Its local and remote vCards are removed. |
| Create a contact only in Nextcloud | Sync deletes it from Contacts. |
| Edit a contact in Nextcloud | Sync restores the Frappe version, even if both sides changed. |
| Delete a contact in Nextcloud | Sync republishes it if it still qualifies in Frappe. |

**Empty source protection.** If no Frappe contacts qualify, normal Sync stops before contacting Nextcloud. Use **Force Delete** only if you intend to allow the entire Contacts address book to be emptied. Deleting local vCards alone never authorizes remote deletion.

## Setup and operation

This branch supports Frappe and ERPNext v16 from 16.6.0 onward. The app extends Contact and Customer and requires a worker on the `long` queue.

1. In **Nextcloud Settings**, enter the CardDAV URL, account email and app password. Enable the integration and save.
2. Run **Nextcloud → Discover** to refresh the configuration and check the Contacts collection. Discover can create the collection if missing.
3. Run **Nextcloud → Sync** once. The background job builds a fresh export from Frappe, discovers Contacts and runs both reconciliation passes. Wait for completion in Desk or check **RQ Job** for the result.

On upgrade, **Discover** refreshes the old configuration. Sync uses the saved settings directly. **Create Config File** and **Create vCards** are not required before each sync.

**Create vCards** rebuilds the local cache and removes stale cards. **Delete vCards** clears local vCards only. Neither action contacts Nextcloud. Sync rebuilds the cache even if it was empty.

Sync is manual. Changes made while a job is running may need the next sync.
