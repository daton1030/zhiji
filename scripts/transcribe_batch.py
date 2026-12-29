"""Read local audio and create a resumable offline transcription manifest."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RATE = 16000
AUDIO = {'.wav', '.m4a', '.mp3', '.aac', '.ogg', '.flac', '.amr', '.opus', '.aiff'}
TEMP = {'.part', '.tmp', '.crdownload', '.download'}


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def publish(path, data):
    # Publish complete files only. Never replace an existing transcript.
    if path.is_symlink():
        raise ValueError('unsafe_destination')
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        try:
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
        finally:
            tmp.unlink()
    if path.is_symlink() or path.read_bytes() != data:
        raise ValueError('output_conflict')


def lock(folder):
    guard = folder / '.writing'
    if guard.is_symlink():
        raise ValueError('unsafe_lock')
    f = guard.open('a+b')
    if os.name == 'nt':
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return f


def pcm_blocks(path, opt):
    args = [opt.ffmpeg, '-v', 'error', '-nostdin', '-xerror',
            '-protocol_whitelist', 'file', '-format_whitelist',
            'wav,mp3,aac,mov,flac,ogg,amr,aiff', '-i', str(path),
            '-map', '0:a:0', '-ar', str(RATE), '-ac', '1', '-f', 's16le', '-']
    width = opt.seconds * RATE * 2
    overlap = opt.overlap_ms * 32
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            offset, tail = 0, b''
            while True:
                fresh = proc.stdout.read(width - len(tail))
                if not fresh:
                    break
                buf = tail + fresh
                if len(buf) % 2:
                    raise ValueError('short_sample')
                yield offset, buf
                if len(buf) < width:
                    break
                offset += (width - overlap) // 2
                tail = buf[-overlap:] if overlap else b''
            if proc.wait():
                raise ValueError('decode_failed')
        finally:
            if proc.poll() is None:
                proc.kill()


def recognize(engine, pcm):
    import numpy as np
    samples = np.frombuffer(pcm, dtype='<i2').astype('float32') / 32768
    if not samples.any():
        return '', 'silence'
    if len(samples) < 1600:
        return '', 'too_short'
    stream = engine.create_stream()
    stream.accept_waveform(RATE, samples)
    engine.decode_stream(stream)
    text = stream.result.text
    chars = re.sub(r'[\W_]', '', text)
    if not chars:
        return text, 'empty'
    if len(chars) < 2 or re.fullmatch(r'(.)\1+|你好|喂喂|合同|收到|好的|没有|知道了', chars):
        return text, 'fragment'
    return text, 'weak' if abs(samples).max() < 0.003 else 'text'


def segment(folders, config, sha, offset, pcm, engine):
    key = dict(config=config, audio=sha, pcm=digest(pcm),
               start=offset, end=offset + len(pcm) // 2)
    name = digest(encode(key)) + '.json'
    files = [d / name for d in folders]
    for f in files:
        if f.is_symlink():
            raise ValueError('unsafe_cache')
    existing = next((p for p in files if p.exists()), None)
    if existing:
        data = existing.read_bytes()
        item = json.loads(data)
        if item['key'] != key or item['check'] != digest(encode([key, item['text'], item['quality']])):
            raise ValueError('cache_conflict')
    else:
        text, quality = recognize(engine, pcm)
        item = dict(key=key, text=text, quality=quality, check=digest(encode([key, text, quality])))
        data = encode(item)
    for p in files:
        publish(p, data)
    if files[0].samefile(files[1]):
        raise ValueError('not_two_copies')
    return [offset / RATE, key['end'] / RATE, item['text'], item['quality'], name], bool(existing)


def batch(opt, root, out):
    import sherpa_onnx as so
    import numpy as np
    folders = [out / 'raw', out / 'mirror']
    for d in folders:
        if d.is_symlink():
            raise ValueError('unsafe_cache')
        d.mkdir(exist_ok=True)
    config = dict(schema=1, engine=so.__version__, numpy=np.__version__,
                  model=file_hash(opt.model), tokens=file_hash(opt.tokens),
                  seconds=opt.seconds, overlap_ms=opt.overlap_ms, threads=opt.threads)
    engine = so.OfflineRecognizer.from_sense_voice(
        model=str(opt.model.resolve()), tokens=str(opt.tokens.resolve()),
        num_threads=opt.threads, use_itn=True)
    sources, records = [], {}
    used = reused = 0
    for parent, dirs, names in os.walk(root, onerror=fail):
        dirs.sort()
        for name in sorted(dirs + names):
            p = Path(parent) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                sources.append(dict(path=rel, state='skipped_link'))
                if name in dirs:
                    dirs.remove(name)
                continue
            if name in dirs or p.suffix.lower() not in AUDIO | TEMP:
                continue
            row = dict(path=rel, state='pending')
            sources.append(row)
            try:
                before = p.stat()
                if not p.is_file() or p.suffix.lower() in TEMP or time.time() - before.st_mtime < opt.min_age:
                    continue
                sha = file_hash(p)
                row.update(size=before.st_size, sha=sha)
                new = sha not in records
                if new:
                    rec = dict(parts=[], errors=[])
                    did_work = False
                    try:
                        for pos, pcm in pcm_blocks(p, opt):
                            if opt.limit and used >= opt.limit:
                                key = dict(config=config, audio=sha, pcm=digest(pcm),
                                           start=pos, end=pos + len(pcm) // 2)
                                if not (folders[0] / (digest(encode(key)) + '.json')).exists():
                                    row['state'] = 'deferred'
                                    break
                            part, hit = segment(folders, config, sha, pos, pcm, engine)
                            rec['parts'].append(part)
                            reused += hit
                            did_work |= not hit
                        if not rec['parts']:
                            rec['errors'].append('no_samples')
                    except Exception as exc:
                        rec['errors'].append('decode_failed' if str(exc) == 'decode_failed'
                                             else 'segment_failed_' + type(exc).__name__)
                    if row['state'] == 'deferred':
                        continue
                    if did_work:
                        used += 1
                if p.is_symlink() or file_hash(p) != sha or p.stat().st_mtime_ns != before.st_mtime_ns:
                    row['state'] = 'changed'
                    continue
                if new:
                    rec['duration'] = rec['parts'][-1][1] if rec['parts'] else None
                    records[sha] = rec
                row['state'] = 'linked'
            except OSError:
                row['state'] = 'read_failed'
    bad = sum(s['state'] != 'linked' for s in sources)
    errors = sum(bool(r['errors']) for r in records.values())
    data = encode(dict(format='zhiji.audio.1', config=config, sources=sources, records=records))
    target = out / ('batch-' + digest(data) + '.json')
    publish(target, data)
    review = sum(any(part[3] != 'text' for part in rec['parts']) for rec in records.values())
    print(f'sources={len(sources)} review={review} unique={len(records)} unresolved={bad} '
          f'failed={errors} reused_segments={reused}', file=sys.stderr)
    print(target)
    return 2 if bad or errors or review or not records else 0


def fail(exc):
    raise exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--model', required=True, type=Path)
    parser.add_argument('--tokens', required=True, type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--seconds', type=int, default=25)
    parser.add_argument('--overlap-ms', type=int, default=500)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--min-age', type=int, default=8)
    parser.add_argument('--limit', type=int, default=0)
    opt = parser.parse_args()
    root, out = opt.input.resolve(), opt.output.resolve()
    if (not root.is_dir() or root == out or root in out.parents or out in root.parents
            or opt.input.is_symlink() or opt.output.is_symlink()
            or not 1 <= opt.seconds <= 60 or not 0 <= opt.overlap_ms <= opt.seconds * 500
            or opt.min_age < 0 or opt.limit < 0 or not 1 <= opt.threads <= 64):
        parser.error('Use separate directories and valid segment, age, limit and thread settings.')
    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=True)
    with lock(out):
        return batch(opt, root, out)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        sys.exit('Check input, output lock, model and dependencies: ' + type(error).__name__)

