"""Offline contract tests for the optional Google importer."""
import hashlib
import io
from pathlib import Path
import tempfile
from unittest.mock import patch

from google_import import DRIVE, PHOTOS, Google, RAW, fetch, selection, supported

payload = b'II*\0' + bytes(range(256))


class Fake:
    calls = []

    def api(self, url, method='GET'):
        self.calls.append((method, url))
        if url.startswith(DRIVE + '?'):
            assert 'trashed+%3D+false' in url
            if 'pageToken=' not in url:
                return dict(nextPageToken='page2', files=[])
            return dict(files=[dict(id='abc', name='file.cr3', size=str(len(payload)),
                                    sha256Checksum=hashlib.sha256(payload).hexdigest())])
        if method == 'POST':
            return dict(id='session', pickerUri='https://photos.google.com/picker/test')
        if method == 'DELETE':
            return {}
        if url == PHOTOS + '/sessions/session':
            return dict(mediaItemsSet=True)
        assert url == PHOTOS + '/mediaItems?sessionId=session'
        return dict(mediaItems=[dict(type='PHOTO', mediaFile=dict(
            filename='file.dng', baseUrl='https://lh3.googleusercontent.com/original'))])

    def open(self, url):
        result = io.BytesIO(payload)
        result.headers = {'Content-Length': str(len(payload))}
        return result


def refused(error, function, *args):
    try:
        function(*args)
    except error:
        return
    raise AssertionError("Expected refusal")


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    client = Fake()
    with selection(client, 'test') as drive:
        item, = drive
        assert item[1].startswith(DRIVE + '/abc?alt=media')
        refused(ValueError, fetch, client, folder, (*item[:3], 'bad hash'))
        assert not list(folder.iterdir())
        path = Path(fetch(client, folder, item))
        refused(FileExistsError, fetch, client, folder, item)
        assert path.read_bytes() == payload
    with patch("google_import.time.sleep"), selection(client, None) as photos:
        item, = photos
        assert item[1].endswith('=d')
        assert Path(fetch(client, folder, item)).read_bytes() == payload
    assert client.calls[-1] == ('DELETE', PHOTOS + '/sessions/session')
    for name in ['../bad.ARW', '/bad.raf', '.hidden.NEF', 'file.jpg', 'a\0.cr3']:
        assert not supported(name)
    refused(ValueError, Google('test').open, 'https://photos.example.invalid/token')
    assert len(RAW) == 24
print("Passed offline Drive and Photos pagination, picker lifecycle, integrity and collision tests.")
