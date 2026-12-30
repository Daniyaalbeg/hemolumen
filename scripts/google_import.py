"""Optional RAW download helper for Drive folders and the Google Photos Picker.

Provide a short-lived OAuth access token via the terminal prompt or
HEMOLUMEN_GOOGLE_TOKEN. Never pass credentials in command arguments.
"""
import argparse
from contextlib import contextmanager
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

DRIVE = 'https://www.googleapis.com/drive/v3/files'
PHOTOS = 'https://photospicker.googleapis.com/v1'
RAW = set("arw cr2 cr3 crw nef nrw raf dng orf rw2 pef srw srf sr2 3fr fff iiq erf mef mos mrw raw rwl x3f".split())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Google:
    def __init__(self, token):
        if not token or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError("An OAuth access token is required.")
        self.opener = build_opener(NoRedirect())
        self.token = token

    def open(self, url, method='GET'):
        parts = urlsplit(url)
        if (parts.scheme != 'https' or parts.port not in (None, 443) or parts.username is not None
                or not (parts.hostname in ('www.googleapis.com', 'photospicker.googleapis.com')
                        or (parts.hostname or '').endswith('.googleusercontent.com'))):
            raise ValueError("Unexpected Google download host.")
        request = Request(url, method=method, data=b'{}' if method == 'POST' else None,
                          headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            return self.opener.open(request, timeout=90)
        except HTTPError as e:
            raise ValueError(f"Google request failed (HTTP {e.code}). Check access and OAuth scope.") from None

    def api(self, url, method='GET'):
        with self.open(url, method) as response:
            return json.load(response)


def pages(client, endpoint, options, key):
    query = dict(options)
    seen = set()
    while True:
        page = client.api(endpoint + '?' + urlencode(query))
        if page.get('incompleteSearch'):
            raise ValueError("Incomplete search. Choose a smaller folder.")
        yield from page.get(key, [])
        token = page.get('nextPageToken')
        if not token:
            return
        if token in seen:
            raise ValueError("Google returned a repeated page token.")
        seen.add(token)
        query['pageToken'] = token


def drive_items(client, folder):
    if not re.fullmatch('[a-zA-Z0-9_-]+', folder):
        raise ValueError("Supply a Drive folder ID.")
    params = {'q': f"'{folder}' in parents and trashed = false", 'pageSize': 1000,
              'fields': 'nextPageToken,incompleteSearch,files(id,name,size,sha256Checksum)',
              'supportsAllDrives': 'true', 'includeItemsFromAllDrives': 'true'}
    for item in pages(client, DRIVE, params, 'files'):
        if 'size' in item:
            url = DRIVE + '/' + quote(item['id'], safe='') + '?alt=media&supportsAllDrives=true'
            yield item['name'], url, int(item['size']), item.get('sha256Checksum')


def picked_items(client, session):
    for item in pages(client, PHOTOS + '/mediaItems', {'sessionId': session}, 'mediaItems'):
        if item.get('type') == 'PHOTO':
            media = item['mediaFile']
            yield media['filename'], media['baseUrl'] + '=d', None, None


def seconds(text):
    if not re.fullmatch(r'\d+(?:\.\d+)?s', text):
        raise ValueError("Invalid polling interval.")
    return max(1.0, float(text[:-1]))


@contextmanager
def selection(client, folder):
    if folder:
        yield drive_items(client, folder)
        return
    session = client.api(PHOTOS + '/sessions', 'POST')
    session_id = session['id']
    url = PHOTOS + '/sessions/' + quote(session_id, safe='')
    try:
        picker = session['pickerUri']
        if not picker.startswith('https://photos.google.com/') or not picker.isprintable():
            raise ValueError("Unexpected Google Photos picker URL.")
        print("Select photos at", picker, file=sys.stderr, flush=True)
        deadline = time.monotonic() + 900
        while not session.get('mediaItemsSet'):
            poll = session.get('pollingConfig', {})
            wait = seconds(poll.get('pollInterval', '5s'))
            if wait > seconds(poll.get('timeoutIn', '900s')) or time.monotonic()+wait > deadline:
                raise ValueError("Selection expired.")
            time.sleep(wait)
            session = client.api(url)
        yield picked_items(client, session_id)
    finally:
        try:
            client.api(url, 'DELETE')
        except (OSError, ValueError):
            print("Could not close the picker session. It will expire automatically.", file=sys.stderr)


def supported(name):
    return (isinstance(name, str) and name.isprintable() and not name.startswith('.')
            and '/' not in name and '\\' not in name and ':' not in name
            and Path(name).suffix[1:].lower() in RAW and len(name.encode()) <= 255)


def fetch(client, directory, item):
    name, url, size, checksum = item
    if not supported(name):
        raise ValueError("Unsupported or unsafe RAW name.")
    path = directory / name
    digest = hashlib.sha256()
    if path.is_symlink() or path.exists():
        raise FileExistsError("Name in use.")
    with tempfile.NamedTemporaryFile(dir=directory, prefix='.hl-import-') as tmp:
        with client.open(url) as stream:
            length = stream.headers.get('Content-Length')
            while chunk := stream.read(1024*1024):
                tmp.write(chunk)
                digest.update(chunk)
        if any(n is not None and int(n) != tmp.tell() for n in (length, size)) or tmp.tell() < 64:
            raise ValueError("Incomplete download.")
        if checksum and digest.hexdigest() != checksum:
            raise ValueError("Drive checksum mismatch.")
        tmp.seek(0)
        if tmp.read(16).startswith((b'\xff\xd8\xff', b'\x89PNG', b'<!DOCTYPE', b'<html')):
            raise ValueError("Google returned a rendered preview instead of RAW data.")
        os.fsync(tmp.fileno())
        # Publish only fully received files. link fails if another writer won.
        os.link(tmp.name, path)
    return str(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--drive', metavar='FOLDER_ID')
    source.add_argument('--photos', action='store_true')
    parser.add_argument('--to', required=True, type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    client = Google(os.environ.get('HEMOLUMEN_GOOGLE_TOKEN') or getpass.getpass('OAuth access token: '))
    report = dict(files=[], skipped=[], failed=[], dry_run=args.dry_run)
    try:
        with selection(client, args.drive) as items:
            for item in items:
                name = item[0]
                if not supported(name):
                    report['skipped'].append(name)
                    continue
                if args.dry_run:
                    report['files'].append(str(args.to/name))
                    continue
                try:
                    args.to.mkdir(parents=True, exist_ok=True)
                    report['files'].append(fetch(client, args.to, item))
                except FileExistsError:
                    report['skipped'].append(name)
                except (ValueError, OSError) as exc:
                    report['failed'].append([name, type(exc).__name__])
    except (OSError, ValueError, KeyError) as exc:
        report['failed'].append(['session', str(exc) if isinstance(exc, ValueError) else type(exc).__name__])
    print(json.dumps(report))
    return int(bool(report['failed']))


if __name__ == '__main__':
    sys.exit(main())
