"""Clean explicit WeChat exports offline. No login, directory scan or write-back."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys

FORMAT = 'zhiji.wechat.1'
CORE = 'time account chat_type chat_id sender_id msg_id type text'.split()
OPTIONAL = 'sender_name quote mentions target_id status'.split()
KINDS = set('text system recall quote image voice video file sticker link call'.split())
ID_FIELDS = ('account', 'chat_id', 'sender_id', 'msg_id', 'target_id')
UNKNOWN = {'', '-', '0', 'null', 'none', 'unknown', '未知', 'me', 'self', '我'}
RECALL = re.compile(r'撤回|recalled a message', re.I)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate_key')
        obj[key] = value
    return obj


def parse(text):
    return json.loads(text, object_pairs_hook=unique,
                      parse_constant=lambda _: fail('invalid_number'))


def fail(code):
    raise ValueError(code)


def moment(value, default):
    if type(value) not in (int, str):
        fail('time')
    value = str(value).strip()
    if re.fullmatch(r'[0-9]{10}([0-9]{3})?', value):
        millis = int(value) * (1000 if len(value) == 10 else 1)
        dt = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=millis)
    else:
        if not re.fullmatch(r'\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d{1,6})?)?(Z|[+-]\d\d:\d\d)?', value):
            fail('time')
        if re.search(r'[+-](?:2[4-9]|[3-9]\d):\d\d$|[+-]\d\d:[6-9]\d$', value):
            fail('zone')
        value = re.sub(r'\.([0-9]{1,6})', lambda m: '.' + m[1].ljust(6, '0'), value)
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            if not default:
                fail('timezone_required')
            dt = dt.replace(tzinfo=default)
    return dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def normalized(obj, default):
    if not isinstance(obj, dict) or not set(CORE) <= obj.keys() or obj.keys() - set(CORE + OPTIONAL):
        fail('fields')
    row = {k: obj.get(k, '') for k in CORE + OPTIONAL}
    for k in ID_FIELDS:
        v = row[k]
        if v is None:
            v = ''
        if type(v) not in (int, str) or (isinstance(v, int) and v < 0):
            fail('identity')
        value = str(v)
        if value.strip() != value or any(ord(c) < 32 for c in value):
            fail('identity')
        row[k] = '' if value.casefold() in UNKNOWN else value
    row['time'] = moment(row['time'], default)
    if row['text'] is None:
        row['text'] = ''
    if not all(isinstance(v, str) for v in row.values()):
        fail('field_type')
    if row['chat_type'] not in ('private', 'group') or row['type'] not in KINDS:
        fail('kind')
    if row['status'] not in ('', 'ok', 'failed', 'pending', 'recalled'):
        fail('status')
    if row['status'] == 'ok':
        row['status'] = ''
    encode(row)
    return row


def read_rows(data, suffix):
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError:
        yield 'file', None, 'encoding'
        return
    if not text.strip():
        yield 'file', None, 'empty_file'
    elif suffix == '.json':
        try:
            items = parse(text)
        except (ValueError, RecursionError):
            yield 'file', None, 'json_parse'
            return
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list) or not items:
            yield 'file', None, 'json_shape'
            return
        for i, item in enumerate(items, 1):
            yield f'item:{i}', item, None
    elif suffix == '.jsonl':
        for i, line in enumerate(text.split('\n'), 1):
            if not line.strip():
                continue
            try:
                item = parse(line)
            except (ValueError, RecursionError):
                yield f'line:{i}', line, 'json_parse'
            else:
                yield f'line:{i}', item, None
    else:
        reader = csv.reader(io.StringIO(text, newline=''),
                            delimiter=',' if suffix == '.csv' else '\t', strict=True)
        start = 1
        try:
            header = next(reader)
            if (len(set(header)) != len(header) or not set(CORE) <= set(header)
                    or set(header) - set(CORE + OPTIONAL)):
                yield 'file', None, 'header'
                return
            seen = False
            while True:
                start = reader.line_num + 1
                row = next(reader, None)
                if row is None:
                    break
                if not row:
                    continue
                seen = True
                position = f'line:{start}-{reader.line_num}'
                if len(row) != len(header):
                    yield position, row, 'columns'
                else:
                    yield position, dict(zip(header, row)), None
            if not seen:
                yield 'file', None, 'no_rows'
        except (csv.Error, StopIteration):
            yield f'line:{start}-EOF', None, 'table_parse'


def marks(row):
    flags = []
    kind, status, text = row['type'], row['status'], row['text']
    if not row['account'] or not row['chat_id'] or not row['sender_id']:
        flags.append('identity_unknown')
    if row['target_id'] and kind not in ('recall', 'quote') and status != 'recalled':
        flags.append('target_reference')
    if not row['msg_id']:
        flags.append('id_missing')
    if not text.strip():
        flags.append('empty')
    if status in ('failed', 'pending'):
        flags.append(status)
    if kind == 'recall' or status == 'recalled' or (kind == 'system' and RECALL.search(text)):
        flags.append('recall')
    if kind == 'quote' or row['quote'] or text.lstrip().startswith(('>', '引用：', '引用:')):
        flags.append('quote')
    if row['mentions'] or '@' in text or '＠' in text:
        flags.append('mention')
    if kind in ('voice', 'image', 'video', 'file', 'sticker', 'call') or re.fullmatch(
            r'\[(图片|语音|视频|文件|表情|image|voice)\]', text.strip(), re.I):
        flags.append('media_unread')
    if kind == 'system':
        flags.append('system')
    return flags


def key_for(scope, row, mid):
    if not all((mid, row['account'], row['chat_id'])):
        return None
    account = row['account'] if row['chat_type'] == 'private' else ''
    return (scope, row['chat_type'], account, row['chat_id'], mid)


def summarize(scope, observations):
    grouped = defaultdict(lambda: defaultdict(list))
    problems, recalled, disputed = [], set(), set()
    for token, obs in sorted(observations.items()):
        if 'error' in obs:
            problems.append(obs)
            continue
        row = obs['row']
        key = key_for(scope, row, row['msg_id'])
        # Names and receiving accounts belong to sources, not group identity.
        payload = {k: v for k, v in row.items() if k not in ('account', 'sender_name')}
        variant = digest(encode(payload)) if row['sender_id'] else token
        grouped[key or ('unverified', token)][variant].append(obs)

    messages = []
    for key, variants in grouped.items():
        conflict = len(variants) > 1
        for items in variants.values():
            row = items[0]['row']
            flags = marks(row)
            if conflict:
                flags.append('id_conflict')
            # A recalled quote is about the quote itself. Only a separate
            # notice may point at another message, never the quote's parent.
            if row['status'] == 'recalled':
                flags.append('self_recalled')
            elif 'recall' in flags and row['type'] in ('recall', 'system'):
                target = key_for(scope, row, row['target_id'])
                if not target or target not in grouped or target == key:
                    flags.append('recall_unlinked')
                elif conflict or len(grouped[target]) != 1 or 'id_missing' in flags or 'identity_unknown' in flags:
                    disputed.add(target)
                elif row['status'] not in ('failed', 'pending'):
                    recalled.add(target)
            body = {k: v for k, v in row.items() if k not in ('account', 'sender_name')}
            body['sources'] = [dict(it['source'], account=it['row']['account'],
                                    sender_name=it['row']['sender_name']) for it in items]
            body['flags'] = flags
            body['author'] = None if conflict or 'identity_unknown' in flags or 'system' in flags else [scope, row['sender_id']]
            body['clean'] = row['text'].replace('\r\n', '\n').replace('\r', '\n').strip()
            body['key'] = key
            messages.append(body)

    for m in messages:
        key = m.pop('key')
        flags = m['flags']
        if key in disputed:
            flags.append('recall_disputed')
        elif key in recalled:
            flags.append('recall_target')
        # A system row is noise only when it has no other review flags.
        if flags == ['system']:
            m['route'] = 'system'
        else:
            m['route'] = 'review' if flags else 'text'
    messages.sort(key=lambda x: (datetime.fromisoformat(x['time'].replace('Z', '+00:00')), x['chat_id'], x['msg_id'], x['sources'][0]['token']))
    routes = Counter(m['route'] for m in messages)
    duplicates = sum(len(m['sources']) - 1 for m in messages)
    assert len(observations) == len(problems) + sum(routes.values()) + duplicates
    coverage = [messages[0]['time'], messages[-1]['time']] if messages else []
    return dict(messages=messages, coverage_utc=coverage, errors=problems, counts=dict(
        observations=len(observations), errors=len(problems), messages=len(messages),
        duplicates=duplicates, text=routes['text'], system=routes['system'], review=routes['review']))


def previous(path, config):
    if not path:
        return {}
    if path.is_symlink() or not path.is_file():
        fail('previous')
    doc = parse(path.read_text(encoding='utf8'))
    checksum = doc.pop('sha256')
    if doc['config'] != config or checksum != digest(encode(doc)):
        fail('previous_mismatch')
    obs = {}
    for problem in doc['errors']:
        obs[problem['source']['token']] = problem
    for msg in doc['messages']:
        fields = {k: msg[k] for k in CORE + OPTIONAL if k not in ('account', 'sender_name')}
        for origin in msg['sources']:
            source = dict(origin)
            row = dict(fields, account=source.pop('account'), sender_name=source.pop('sender_name'))
            obs[source['token']] = dict(row=row, source=source)
    if len(obs) != doc['counts']['observations']:
        fail('previous_count')
    return obs


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('inputs', nargs='+', type=Path)
    parser.add_argument('-o', '--output', required=True, type=Path)
    parser.add_argument('--scope', required=True, help='Verified identifier namespace')
    parser.add_argument('--offset', help='Fixed default for naive timestamps, e.g. +08:00')
    parser.add_argument('--previous', type=Path)
    try:
        opt = parser.parse_args()
    except SystemExit as exc:
        return 1 if exc.code else 0
    if any(opt.output.resolve() == p.resolve() for p in opt.inputs):
        sys.exit('Use a separate new report file.')
    if not opt.scope.strip() or opt.scope != opt.scope.strip():
        sys.exit('Provide an explicit stable scope.')
    zone = None
    if opt.offset:
        if not re.fullmatch(r'[+-](?:0\d|1\d|2[0-3]):[0-5]\d', opt.offset):
            sys.exit('Expected a fixed UTC offset.')
        zone = datetime.fromisoformat('2000-01-01T00:00:00' + opt.offset).tzinfo
    config = dict(format=FORMAT, platform='wechat', scope=opt.scope, offset=opt.offset)
    os.umask(0o077)
    obs = previous(opt.previous, config)
    before, scanned = len(obs), 0
    for path in opt.inputs:
        suffix = path.suffix.lower()
        if suffix not in ('.txt', '.md', '.markdown', '.csv', '.json', '.jsonl'):
            sys.exit('Use TXT/MD, CSV, JSON or JSONL.')
        if path.is_symlink() or not path.is_file() or (opt.previous and path.samefile(opt.previous)):
            sys.exit('Pass regular local export files only.')
        data = path.read_bytes()
        file_sha = digest(data)
        origin = digest(os.fsencode(path.resolve()))
        for position, obj, error in read_rows(data, suffix):
            scanned += 1
            try:
                row = None if error else normalized(obj, zone)
            except (ValueError, TypeError, OverflowError, RecursionError):
                row, error = None, 'check_fields_or_time'
            # Stable across an append to the same export; no cross-file guess for missing IDs.
            try:
                identity = digest(encode(obj)) if obj is not None else file_sha
            except (ValueError, RecursionError):
                identity = file_sha
            token = digest(encode([origin, position, identity]))
            if token not in obs:
                source = dict(name=path.name, file_sha=file_sha, position=position, token=token)
                if error:
                    obs[token] = dict(source=source, error=error)
                else:
                    source['original_time'] = obj['time']
                    obs[token] = dict(source=source, row=row)
    doc = dict(config=config, **summarize(opt.scope, obs))
    doc['sha256'] = digest(encode(doc))
    payload = encode(doc) + b'\n'
    with opt.output.open('xb') as output:
        output.write(payload)
    if opt.output.read_bytes() != payload:
        fail('readback')
    added = len(obs) - before
    print(json.dumps(dict(scanned=scanned, added=added, replayed=scanned - added, **doc['counts'])))
    return 2 if doc['errors'] or doc['counts']['review'] else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit('Check input, prior report and unused output path: ' + type(exc).__name__)