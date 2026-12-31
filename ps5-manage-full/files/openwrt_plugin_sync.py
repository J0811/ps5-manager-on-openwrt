"""Conservative, opt-in updates to the router's local repository only."""
from collections import Counter
from contextlib import contextmanager
from copy import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.error
import urllib.parse

import openwrt_proxy
import plugin_updates as upstream


INDEXES = (upstream.DEFAULT_URL, *upstream.FALLBACK_URLS)
MIRROR = 'https://github.com/itsPLK/ps5-payloads-mirror/releases/download/payloads-mirror/'
ASSET_HOSTS = ('release-assets.githubusercontent.com', 'objects.githubusercontent.com',
               'github-releases.githubusercontent.com')


def _version(value):
    """Unknown or pre-release labels require a manual decision. 1.0 == 1.0.0."""
    text = str(value or '').strip()
    if not re.fullmatch(r'[vV]?[0-9]+(?:\.[0-9]+){0,3}', text) or len(text) > 32:
        return ()
    parts = tuple(map(int, text.lstrip('vV').split('.')))
    return parts + (0,) * (4 - len(parts))


def candidates(updates):
    """Use the just-refreshed index. Fuzzy matches can notify, never publish."""
    cache = updates._cache()
    if cache.get('error') or not cache.get('checked_at'):
        return []
    official = updates.url in INDEXES and cache.get('url') in INDEXES
    index = [entry for entry in map(upstream._clean_entry, cache.get('payloads', [])) if entry]
    by_name = {entry['name'].lower(): entry for entry in index}
    ordered = sorted(index, key=lambda entry: len(entry['name']), reverse=True)
    names = Counter(entry['name'].lower() for entry in index)
    filenames = Counter(entry['filename'].lower() for entry in index)
    hashes = Counter(entry['checksum'] for entry in index)
    repo = updates.repo
    with repo.lock:
        items = repo.catalog()['payloads']
        states = updates.status()['items']
        history = repo.history()
    matches = [(item, upstream.match_upstream(item, index, by_name, ordered)) for item in items]
    owners = Counter(entry['name'].lower() for _, entry in matches if entry)
    ids = Counter(repo.entry_id(item) for item in items)
    local_files = Counter(str(item.get('filename') or '').lower() for item in items)
    results = []
    for item, entry in matches:
        filename = item.get('filename')
        if not entry or states.get(filename, {}).get('state') != 'available':
            continue
        key = repo.entry_id(item)
        local_sum = str(item.get('checksum') or '').lower()
        old, new = _version(item.get('version')), _version(entry['version'])
        name = entry['name'].lower()
        target = entry['filename']
        # A stale explicit binding may not silently fall back to a similar name.
        binding = str(item.get('upstream') or item.get('name') or '').strip().lower()
        eligible = bool(
            official and entry['url'] == MIRROR + target
            and binding == name and names[name] == owners[name] == ids[key] == 1
            and filenames[target.lower()] == hashes[entry['checksum']] == 1
            and local_files[filename.lower()] == 1
            and (filename == target or not local_files[target.lower()])
            and upstream._FILENAME.fullmatch(filename)
            and Path(filename).suffix.lower() == Path(target).suffix.lower()
            and old and new > old and upstream._DIGEST.fullmatch(local_sum)
            and not any(record['checksum'] == entry['checksum'] for record in history.get(key, ()))
        )
        results.append({'id': key, 'name': str(item.get('name') or filename),
                        'filename': filename, 'local_checksum': local_sum,
                        'local_version': str(item.get('version') or ''),
                        'version': entry['version'], 'checksum': entry['checksum'],
                        'eligible': eligible, '_local': item, '_target': entry})
    return results


class _ReleaseRedirect(upstream._HttpsOnlyRedirect):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if target.scheme != 'https' or target.netloc.lower() not in ASSET_HOSTS:
            raise urllib.error.HTTPError(req.full_url, code, 'Unapproved release redirect', headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(updates, candidate):
    # Do not modify the manual updater's opener or accept arbitrary source_direct
    # addresses. The mirror serves the exact same SHA-256 verified bytes.
    entry = dict(candidate['_target'], source_direct='')
    downloader = copy(updates)
    downloader._report = updates._report
    if downloader.opener is upstream._open:
        downloader.opener = lambda request, timeout: openwrt_proxy.fetch(
            'download', request, timeout, _ReleaseRedirect)
    return downloader._release_bytes(entry, candidate['filename'])


def _digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def _rollback_on_failure(repo, candidate, history, size):
    """RepoManager upgrades span several renames. Retain originals until all succeed."""
    current = repo.payloads / candidate['filename']
    new = repo.payloads / candidate['_target']['filename']
    archive = repo.versions / candidate['local_checksum']
    originals = [repo.catalog_path, current]
    if repo.history_path.exists():
        # A malformed or unreadable history normally looks like an empty one.
        # Never let unattended pruning discard such an archive.
        raw = json.loads(repo.history_path.read_text(encoding='utf-8'))
        if raw.get('plugins') != history:
            raise ValueError('Invalid repository history')
        originals.append(repo.history_path)
    for record in history.get(candidate['id'], ()):
        path = repo.versions / record['checksum']
        if path.is_file():
            originals.append(path)
    if archive.exists() and _digest(archive) != candidate['local_checksum']:
        raise ValueError('Invalid archived plugin')
    needed = size + current.stat().st_size + repo.catalog_path.stat().st_size + 65536
    if repo.history_path.exists():
        needed += repo.history_path.stat().st_size
    temporary = [new.with_name('.' + new.name + '.tmp'), archive.with_name('.' + archive.name + '.tmp')]
    created = [p for p in (new, archive, repo.history_path, *temporary) if not os.path.lexists(p)]
    if any(p.is_symlink() for p in (*originals, *temporary, archive, new, repo.history_path)):
        raise ValueError('Unexpected repository symbolic link')
    with tempfile.TemporaryDirectory(dir=repo.root, prefix='.sync-') as folder:
        saved = []
        for i, path in enumerate(originals):
            backup = Path(folder) / str(i)
            try:
                os.link(path, backup)
            except OSError:
                # Some external storage filesystems do not support hard links.
                shutil.copy(path, backup)
            saved.append((path, backup))
        if shutil.disk_usage(repo.root).free < needed:
            raise OSError('Insufficient space to update plugin')
        try:
            yield
        except BaseException:
            for path, backup in reversed(saved):
                if not path.exists() or not path.samefile(backup):
                    os.replace(backup, path)
            for path in created:
                path.unlink(missing_ok=True)
            raise


def _unchanged(updates, candidate):
    return any(all(candidate.get(k) == v for k, v in row.items()) for row in candidates(updates))


def sync(updates, candidate, guard, on_publish=None):
    """Caller holds applying. Only lock the index and repository during publication."""
    if not candidate['eligible'] or not _unchanged(updates, candidate):
        return False
    repo = updates.repo
    entry = candidate['_target']
    current = repo.payloads / candidate['filename']
    new = repo.payloads / entry['filename']
    try:
        data = _download(updates, candidate)
        if not updates.lock.acquire(blocking=False):
            return False  # A manual refresh is in progress.
        try:
            with guard(), repo.lock:
                if not _unchanged(updates, candidate):
                    return False
                if (not current.is_file() or current.is_symlink() or current.stat().st_size > repo.MAX_UPLOAD
                        or (new != current and os.path.lexists(new))
                        or _digest(current) != candidate['local_checksum']):
                    return False
                updates._report(stage='publishing')
                with _rollback_on_failure(repo, candidate, repo.history(), len(data)):
                    saved = repo.upgrade(candidate['filename'], entry['filename'], data, version=entry['version'],
                                         last_update=entry['last_update'], upstream=entry['name'])
                    if on_publish is not None:
                        on_publish(saved)
                return True
        finally:
            updates.lock.release()
    finally:
        updates._report(reset=True)
