# -*- coding: utf-8 -*-
"""Build the release archives that ship the built-in Python environment.

Why this exists:
    `toolkit/` (portable Python 3.7.6 + adb + every dependency) is 615 MB and is
    excluded by `.gitignore`, so GitHub's "Source code (zip)" never contains it.
    A fresh machine then fails with `[ERROR] toolkit\\python.exe not found.`

Usage:
    toolkit\\python.exe -m dev_tools.make_full_package --tag v1.43.0
    toolkit\\python.exe -m dev_tools.make_full_package --tag v1.43.0 --dry-run

Outputs (dist/, ignored by git):
    AlGS-<tag>-full.zip    -- AlGS/<tracked files> + AlGS/toolkit/** + .algs-version
    AlGS-<tag>-update.zip  -- tracked changes since the previous v* tag + update.json
    toolkit.zip            -- toolkit/** only, downloaded by start_algs.bat

The source part comes from `git ls-files` (tracked files only), so local
config/*.yaml, log/, .workbuddy/, module/pool/ and .git/ never leak into the
package. Commit before building so the archive matches the release tag.
"""
import argparse
import hashlib
import json
import os
import subprocess
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
TOOLKIT = os.path.join(ROOT, 'toolkit')
PREFIX = 'AlGS'
VERSION_FILE = '.algs-version'
UPDATE_MANIFEST = 'update.json'


def tracked_files(root=ROOT):
    """Relative paths of every git-tracked file."""
    out = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root)
    return [p.decode('utf-8') for p in out.split(b'\0') if p]


def toolkit_files():
    """(absolute path, archive path) for every file under toolkit/."""
    for base, dirs, names in os.walk(TOOLKIT):
        dirs[:] = sorted(d for d in dirs if d != '__pycache__')
        for name in sorted(names):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, TOOLKIT).replace(os.sep, '/')
            yield path, 'toolkit/' + rel


def previous_tag(tag, root=ROOT):
    """Nearest v* tag reachable from `tag^`, None for the first release."""
    try:
        out = subprocess.check_output(
            ['git', 'describe', '--tags', '--abbrev=0', '--match', 'v*', tag + '^'],
            cwd=root,
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError:
        return None
    return out.decode('utf-8').strip() or None


def changed_files(previous, tag, root=ROOT):
    """Tracked changes between two tags, split into added/modified/deleted."""
    # Keep non-ASCII paths raw; git quotes them by default and git show/zip then fail.
    out = subprocess.check_output(
        ['git', '-c', 'core.quotepath=false', 'diff', '--name-status', '--no-renames', previous, tag],
        cwd=root,
    )
    changed = {'added': [], 'modified': [], 'deleted': []}
    for line in out.decode('utf-8').splitlines():
        if not line.strip():
            continue
        status, rel = line.split('\t', 1)
        if status == 'D':
            changed['deleted'].append(rel)
        elif status == 'A':
            changed['added'].append(rel)
        else:
            changed['modified'].append(rel)
    return changed


def file_at(tag, rel, root=ROOT):
    """Bytes of `rel` at `tag`, so uncommitted local edits never ship."""
    return subprocess.check_output(['git', 'show', '%s:%s' % (tag, rel)], cwd=root)


def write_full(full, tag, tracked, tk, root=ROOT):
    """Write the full package, including the version marker used by updates."""
    with zipfile.ZipFile(full, 'w', zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as z:
        for rel in tracked:
            z.write(os.path.join(root, rel), PREFIX + '/' + rel)
        for path, rel in tk:
            z.write(path, PREFIX + '/' + rel)
        z.writestr(PREFIX + '/' + VERSION_FILE, tag + '\n')


def write_update(path, manifest, payload):
    """Write one incremental package: update.json + only the changed files."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as z:
        for rel in sorted(payload):
            z.writestr(PREFIX + '/' + rel, payload[rel])
        z.writestr(UPDATE_MANIFEST, json.dumps(manifest, indent=2, sort_keys=True))


def build_update(tag, dist=DIST, root=ROOT):
    """Build AlGS-<tag>-update.zip, or skip when there is no previous tag."""
    previous = previous_tag(tag, root=root)
    if not previous:
        print('update package : no previous tag for %s, skipped' % tag)
        return None

    changed = changed_files(previous, tag, root=root)
    payload = {}
    hashes = {}
    for rel in changed['added'] + changed['modified']:
        data = file_at(tag, rel, root=root)
        payload[rel] = data
        hashes[rel] = hashlib.sha256(data).hexdigest()
    manifest = {
        'from': previous,
        'to': tag,
        'added': changed['added'],
        'modified': changed['modified'],
        'deleted': changed['deleted'],
        'sha256': hashes,
    }

    if not os.path.isdir(dist):
        os.makedirs(dist)
    path = os.path.join(dist, 'AlGS-%s-update.zip' % tag)
    if os.path.isfile(path):
        os.remove(path)
    write_update(path, manifest, payload)
    print('update package : %s (%d added, %d modified, %d deleted)' % (
        os.path.basename(path),
        len(changed['added']),
        len(changed['modified']),
        len(changed['deleted']),
    ))
    return path


def verify_update(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        manifest = json.loads(z.read(UPDATE_MANIFEST).decode('utf-8'))
        expected = set([UPDATE_MANIFEST])
        expected.update(PREFIX + '/' + rel for rel in manifest['sha256'])
        if set(names) != expected:
            raise SystemExit('update package entries do not match update.json')
        for rel, digest in manifest['sha256'].items():
            data = z.read(PREFIX + '/' + rel)
            if hashlib.sha256(data).hexdigest() != digest:
                raise SystemExit('update package sha256 mismatch: %s' % rel)
        print('update package : %d entries' % len(names))


def verify(full, env):
    """Fail loudly if the archives could not boot a fresh machine."""
    with zipfile.ZipFile(full) as z:
        names = set(z.namelist())
        required = [
            PREFIX + '/toolkit/python.exe',
            PREFIX + '/start_algs.bat',
            PREFIX + '/gui.py',
            PREFIX + '/deploy/template',
            PREFIX + '/config/template.json',
            PREFIX + '/' + VERSION_FILE,
        ]
        missing = [n for n in required if n not in names]
        models = [n for n in names if '/cnocr_models/' in n]
        if missing:
            raise SystemExit('full package is missing: %s' % missing)
        if not models:
            raise SystemExit('full package has no cnocr models')
        print('full package  : %d entries, %d OCR model files' % (
            len(names), len(models)))
    with zipfile.ZipFile(env) as z:
        names = set(z.namelist())
        if 'toolkit/python.exe' not in names:
            raise SystemExit('toolkit.zip has no python.exe')
        print('env package   : %d entries' % len(names))


def build(tag, dry_run=False):
    if not os.path.isfile(os.path.join(TOOLKIT, 'python.exe')):
        raise SystemExit('toolkit/python.exe missing, cannot build packages')

    tracked = tracked_files()
    tk = list(toolkit_files())
    full = os.path.join(DIST, 'AlGS-%s-full.zip' % tag)
    env = os.path.join(DIST, 'toolkit.zip')
    update = os.path.join(DIST, 'AlGS-%s-update.zip' % tag)
    previous = previous_tag(tag)
    print('tracked files : %d' % len(tracked))
    print('toolkit files : %d' % len(tk))
    print('previous tag  : %s' % (previous or '<none, update package skipped>'))
    print('outputs       : %s / %s / %s' % (
        os.path.basename(full), os.path.basename(env), os.path.basename(update)))
    if dry_run:
        return

    if not os.path.isdir(DIST):
        os.makedirs(DIST)
    for target in (full, env, update):
        if os.path.isfile(target):
            os.remove(target)

    write_full(full, tag, tracked, tk)
    with zipfile.ZipFile(env, 'w', zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as z:
        for path, rel in tk:
            z.write(path, rel)

    for target in (full, env):
        print('%-30s %.1f MB' % (os.path.basename(target),
                                 os.path.getsize(target) / 1024.0 / 1024))
    verify(full, env)

    path = build_update(tag)
    if path:
        verify_update(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', required=True,
                        help='release tag, e.g. v1.43.0')
    parser.add_argument('--dry-run', action='store_true',
                        help='only count files, do not write archives')
    args = parser.parse_args()
    build(args.tag, args.dry_run)
