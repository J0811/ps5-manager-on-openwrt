"""An opt-in, single-worker schedule for the router's local plugin repository."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
import time

import openwrt_plugin_sync as sync
from plugin_updates import DEFAULT_URL, FALLBACK_URLS
from storage import atomic_write_json

EVENT = 'plugin.updates'
INTERVALS = (6, 12, 24, 48, 168)
MODES = ('manual', 'notify', 'sync')
INVALID = '插件更新计划无效'
DIGEST = re.compile(r'[0-9a-f]{64}')


class Busy(Exception):
    pass


class Cancelled(Exception):
    pass


def _empty():
    return dict(mode='manual', interval_hours=24, grants={}, last_run=0, next_run=0,
                last_result=None, notified=[])


def _read(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        pending = data.get('pending', {}) if isinstance(data, dict) else None
        if (data['mode'] in MODES and type(data['interval_hours']) is int
                and data['interval_hours'] in INTERVALS
                and isinstance(data['grants'], dict)
                and all(isinstance(v, str) and DIGEST.fullmatch(v) for v in data['grants'].values())
                and (data['mode'] == 'sync') == bool(data['grants'])
                and all(type(data[k]) is int and 0 <= data[k] < 10**11 for k in ('last_run', 'next_run'))
                and (data['mode'] != 'manual') == bool(data['next_run'])
                and (data['last_result'] is None or isinstance(data['last_result'], dict))
                and isinstance(pending, dict)
                and all(DIGEST.fullmatch(k) and isinstance(v, dict) and v.get('state') == 'synced'
                        and isinstance(v.get('name'), str) and isinstance(v.get('version'), str)
                        for k, v in pending.items())
                and isinstance(data['notified'], list)
                and all(isinstance(v, str) for v in data['notified'])):
            return data
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    logging.warning('Plugin schedule unreadable, automatic checks disabled')
    return _empty()


def _label(value):
    # Never include source URLs, exception messages or credentials in the digest.
    return re.sub(r'[^\w .+()\-]', '', str(value or ''), flags=re.UNICODE).strip()[:60]


def _grant(item):
    """Bind approval to the bytes, version and identity used to match the index."""
    checksum = str(item.get('checksum') or '').lower()
    if not DIGEST.fullmatch(checksum):
        return ''
    identity = str(item.get('upstream') or item.get('name') or '').strip().lower()
    return hashlib.sha256(json.dumps([checksum, identity, item.get('version')]).encode()).hexdigest()


def _summary(items, failed):
    from openwrt_runtime import web_index
    locale = web_index({})
    title, labels = {
        'index.html': ('插件更新摘要', ('可更新', '已同步至本地', '已跳过', '更新失败', '检查插件更新失败')),
        'index.ja.html': ('プラグインの更新結果', ('更新あり', 'ローカルに同期済み', 'スキップ', '更新失敗', '更新の確認に失敗しました')),
        'index.en.html': ('Plugin updates', ('Available', 'Synced locally', 'Skipped', 'Failed', 'Update check failed')),
    }[locale]
    names = dict(zip(('available', 'synced', 'skipped', 'failed'), labels))
    counts = Counter(item['state'] for item in items)
    lines = [labels[-1]] if failed else []
    if counts:
        lines.append(' · '.join(f'{label} {counts[k]}' for k, label in names.items() if counts[k]))
    for index, item in enumerate(items):
        line = f"{names[item['state']]} · {item['name']} {item['version']}"
        if len('\n'.join(lines)) + len(line) > 975:
            lines.append(f'… +{len(items) - index}')
            break
        lines.append(line)
    return title, '\n'.join(lines)


class PluginSchedule:
    """Persist wall-clock deadlines and coalesce missed intervals after reboot.

    The condition protects configuration and publication, never network I/O.
    A settings change invalidates old downloads before they can be published.
    """
    def __init__(self, path, updates, notifier, clock=time.time):
        self.path = Path(path)
        self.updates = updates
        self.notifier = notifier
        self.clock = clock
        self.data = _read(self.path)
        self.cv = threading.Condition()
        self.revision = 0
        self.worker = None
        self.stopped = self.running = self.requested = False

    def _choices(self):
        repo = self.updates.repo
        choices = {}
        duplicate = set()
        for item in repo.catalog()['payloads']:
            filename = item.get('filename')
            if not isinstance(filename, str) or not repo._FILENAME.fullmatch(filename):
                continue
            key = repo.entry_id(item)
            if key in choices:
                duplicate.add(key)
            choices[key] = (dict(id=key, name=str(item.get('name') or filename)[:120],
                                 filename=filename, version=str(item.get('version') or '')[:32]), _grant(item))
        return {k: v for k, v in choices.items() if k not in duplicate}

    def status(self):
        with self.cv:
            data = self.data
            choices = self._choices()
            plugins = [k for k, value in data['grants'].items()
                       if k in choices and choices[k][1] == value]
            result = {k: data[k] for k in ('mode', 'interval_hours', 'last_run', 'next_run', 'last_result')}
            result.update(running=self.running or self.requested, plugins=plugins,
                          choices=[row for row, grant in choices.values() if grant],
                          stale=len(data['grants']) - len(plugins))
        result['subscribers'] = sum(1 for c in self.notifier.store.list_public()
                                    if c.get('enabled') and c.get('secret_ok') and c.get('has_secret')
                                    and EVENT in (c.get('events') or []))
        return result

    def save(self, body):
        if not isinstance(body, dict) or set(body) != {'mode', 'interval_hours', 'plugins'}:
            raise ValueError(INVALID)
        mode, hours, ids = (body[k] for k in ('mode', 'interval_hours', 'plugins'))
        if (mode not in MODES or type(hours) is not int or hours not in INTERVALS
                or not isinstance(ids, list) or not all(isinstance(k, str) and k for k in ids)
                or len(ids) != len(set(ids)) or (mode != 'sync' and ids)):
            raise ValueError(INVALID)
        with self.cv:
            grants = {}
            if mode == 'sync':
                choices = self._choices()
                if not ids or any(k not in choices or not choices[k][1] for k in ids):
                    raise ValueError('请选择要自动同步的本地插件')
                grants = {k: choices[k][1] for k in ids}
            deadline = int(self.clock()) + 3600 * hours if mode != 'manual' else 0
            data = dict(self.data, mode=mode, interval_hours=hours, grants=grants, next_run=deadline)
            data.pop('pending', None)
            atomic_write_json(self.path, data)
            self.data = data
            self.revision += 1
            self.requested = False
            self.start()

    def start(self):
        with self.cv:
            if self.data['mode'] != 'manual' and self.worker is None and not self.stopped:
                self.worker = threading.Thread(target=self._serve, name='plugin-auto', daemon=True)
                self.worker.start()
            self.cv.notify_all()

    def stop(self):
        with self.cv:
            self.stopped = True
            self.cv.notify_all()
            worker = self.worker
        if worker:
            worker.join(timeout=1)

    def trigger(self):
        with self.cv:
            if self.data['mode'] == 'manual':
                raise ValueError('请先启用插件更新计划')
            if self.running or self.requested or self.stopped or self.updates.applying.locked():
                raise Busy()
            self.requested = True
            self.start()

    @contextmanager
    def _guard(self, revision):
        with self.cv:
            if self.stopped or self.revision != revision:
                raise Cancelled()
            yield

    def _serve(self):
        while True:
            with self.cv:
                if self.stopped or self.data['mode'] == 'manual':
                    self.worker = None
                    return
                remaining = self.data['next_run'] - self.clock()
                if remaining > 0 and not self.requested:
                    # Re-evaluate the wall clock if NTP corrects it after boot.
                    self.cv.wait(min(remaining, 300))
                    continue
                revision, data = self.revision, self.data
                self.running, self.requested = True, False
            try:
                self._run(revision, data)
            except Cancelled:
                pass
            except Exception as exc:
                logging.error('Plugin schedule error (%s)', type(exc).__name__)
                with self.cv:
                    if revision == self.revision:
                        self.data = dict(self.data, next_run=int(self.clock()) + 900)
            finally:
                with self.cv:
                    self.running = False
                    self.cv.notify_all()

    def _run(self, revision, data):
        result = dict(status='ok', available=0, synced=0, skipped=0, failed=0, queued=0, items=[])
        grants = data['grants'].copy()
        notices = dict(data.get('pending', {}))
        if not self.updates.applying.acquire(blocking=False):
            result['status'] = 'busy'
        else:
            try:
                if not self._choices():
                    result['status'] = 'empty'
                else:
                    self._check(revision, grants, result, notices)
            except Cancelled:
                raise
            except Exception as exc:
                logging.warning('Plugin schedule check failed (%s)', type(exc).__name__)
                result.update(status='failed', failed=1)
                notices['check-error'] = None
            finally:
                self.updates.applying.release()
        with self._guard(revision):
            notified = data['notified']
            if result['status'] not in ('busy', 'failed'):
                notified = [key for key in notified if key in notices]
            pending = {key: item for key, item in notices.items() if key not in notified}
            if pending:
                title, body = _summary([v for v in pending.values() if v], 'check-error' in pending)
                key = hashlib.sha256('|'.join(sorted(pending)).encode()).hexdigest()
                result['queued'] = self.notifier.emit(EVENT, title, body, key=key)
                if result['queued']:
                    notified = (notified + list(pending))[-512:]
            now = int(self.clock())
            delay = 900 if result['status'] == 'busy' else 3600 * data['interval_hours']
            self.data = dict(data, grants=grants, notified=notified, last_result=result,
                             last_run=now, next_run=now + delay)
            self.data.pop('pending', None)
            atomic_write_json(self.path, self.data)

    def _published(self, saved, grants, result):
        """Checkpoint each success inside the publication guard, even mid-batch."""
        ident = self.updates.repo.entry_id(saved)
        row = dict(id=ident, name=_label(saved['name']), version=_label(saved['version']), state='synced')
        key = _notice_key(ident, saved['checksum'], 'synced')
        pending = {**self.data.get('pending', {}), key: row}
        progress = dict(result, status='partial', synced=result['synced'] + 1,
                        items=(result['items'] + [row])[:100])
        checkpoint = dict(self.data, grants={**grants, ident: _grant(saved)}, last_result=progress,
                          pending=pending, last_run=int(self.clock()))
        # A write failure propagates into sync's rollback before either lock is released.
        atomic_write_json(self.path, checkpoint)
        self.data = checkpoint
        grants[ident] = checkpoint['grants'][ident]

    def _check(self, revision, grants, result, notices):
        updates = self.updates
        if updates.url not in (DEFAULT_URL, *FALLBACK_URLS):
            raise ValueError('custom index')
        if not updates.lock.acquire(blocking=False):
            result['status'] = 'busy'
            return
        try:
            if updates.check()['error']:
                raise ValueError('no fresh index')
            candidates = sync.candidates(updates)
        finally:
            updates.lock.release()
        for item in candidates:
            ident = item['id']
            state = 'available'
            with self._guard(revision):
                authorized = ident in grants and _grant(item['_local']) == grants[ident]
            if ident in grants:
                state = 'skipped'
                if item['eligible'] and authorized:
                    try:
                        if sync.sync(updates, item, lambda: self._guard(revision),
                                     lambda saved: self._published(saved, grants, result)):
                            state = 'synced'
                    except Cancelled:
                        raise
                    except Exception as exc:
                        logging.warning('Plugin schedule sync failed (%s)', type(exc).__name__)
                        state = 'failed'
                        result['status'] = 'partial'
            result[state] += 1
            row = dict(id=ident, name=_label(item['name']), version=_label(item['version']), state=state)
            if len(result['items']) < 100:
                result['items'].append(row)
            notices[_notice_key(ident, item['checksum'], state)] = row


def _notice_key(ident, checksum, state):
    return hashlib.sha256(json.dumps([ident, checksum, state]).encode()).hexdigest()
