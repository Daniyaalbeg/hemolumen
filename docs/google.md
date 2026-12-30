# Import RAW photos from Google

For direct access, use Google Drive for desktop, mark a folder available offline
and open it in Hemolumen. The app references those local originals. Drive manages
sync. Opening an extracted Google Takeout folder works the same way for supported RAWs.

## Optional download helper

Run [the Python helper](../scripts/google_import.py) from the project root with
Python 3.11 or newer. It downloads RAW files to a local folder. It does not upload
photos or edits, run a sync service, move cloud files or store credentials.

Enable the relevant API in your Google Cloud project. Obtain a short-lived OAuth
access token using your own authorized client. Use the
[Drive API](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)
scope `https://www.googleapis.com/auth/drive.readonly` for an existing folder, or the
[Photos Picker API](https://developers.google.com/photos/picker/guides/get-started-picker)
scope `https://www.googleapis.com/auth/photospicker.mediaitems.readonly` for a selection.
Enter the token at the hidden prompt. For automation, inject `HEMOLUMEN_GOOGLE_TOKEN`
from a secret manager. Keep access tokens and picker URLs out of logs and chat.

```sh
python3 scripts/google_import.py --drive FOLDER_ID --to ~/Pictures/Drive --dry-run
python3 scripts/google_import.py --drive FOLDER_ID --to ~/Pictures/Drive
python3 scripts/google_import.py --photos --to ~/Pictures/Photos
hemolumen open ~/Pictures/Photos
```

Drive lists direct children of the selected folder. For Photos, open the printed
picker link, select items and finish the selection. A session expires after the
service's timeout or 15 minutes. Each invocation creates a new session, including
a dry run. Google Photos only grants access to explicitly selected items.

Choose a local APFS destination. The helper publishes completed downloads using a
hard link from a temporary file in that directory. It checks byte counts and
Drive SHA-256 values when provided. A pre-existing filename is skipped. The JSON
result lists `files`, `skipped` and `failed`. A failure returns a nonzero exit status.
A rendered JPEG or PNG cannot replace the original sensor data. Only supported
RAW extensions are eligible, and the helper rejects obvious preview responses.
Keep your cloud originals until you have verified and backed up the downloads.
