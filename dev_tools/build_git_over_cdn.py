# -*- coding: utf-8 -*-
"""Build the AlGS GitOverCdn incremental pack for one release tag.

Why this exists:
    `deploy/git_over_cdn/client.py` can fast-forward an AlGS clone without
    `git fetch`, by downloading only the git objects added since the previous
    release. This module produces that payload on CI, right after a GitHub
    Release is published.

Usage:
    toolkit\\python.exe -m dev_tools.build_git_over_cdn --tag v1.69.0 --branch master
    toolkit\\python.exe -m dev_tools.build_git_over_cdn --tag v1.69.0 --previous v1.68.1

Outputs (dist/goc/, ignored by git):
    AlGS-<tag>-gitovercdn.zip -- pack-<commit>.pack / pack-<commit>.idx only
    latest.json               -- commit, tag, pack name, size and sha256

The first release has no previous tag: the build prints why and exits without
writing anything, so the client falls back to the plain git updater.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist', 'goc')
SCHEMA = 1
COMMIT_RE = re.compile(r'^[0-9a-f]{40}$')
TAG_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]*$')
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


class GitError(RuntimeError):
    """A git command failed or produced unexpected output."""


def git(*args, **kwargs):
    """Run git in `root` and return stdout bytes, raising on failure."""
    root = kwargs.pop('root', ROOT)
    stdin = kwargs.pop('input', None)
    proc = subprocess.run(
        ['git'] + [str(arg) for arg in args],
        cwd=root,
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        raise GitError('git %s failed: %s' % (
            ' '.join(str(arg) for arg in args),
            proc.stderr.decode('utf-8', 'replace').strip(),
        ))
    return proc.stdout


def resolve_commit(ref, root=ROOT):
    """Full 40-hex commit id of `ref` (tag, branch or sha)."""
    out = git('rev-parse', '--verify', '%s^{commit}' % ref, root=root)
    commit = out.decode('utf-8').strip()
    if not COMMIT_RE.match(commit):
        raise GitError('unexpected commit id for %s: %r' % (ref, commit))
    return commit


def describe_previous(tag, root=ROOT):
    """Nearest reachable tag before `tag`, None for the first release."""
    try:
        out = git('describe', '--tags', '--abbrev=0', '%s^' % tag, root=root)
    except GitError:
        return None
    return out.decode('utf-8').strip() or None


def current_branch(root=ROOT):
    """Current branch, refusing the detached HEAD a tag checkout leaves."""
    out = git('rev-parse', '--abbrev-ref', 'HEAD', root=root)
    branch = out.decode('utf-8').strip()
    if not branch or branch == 'HEAD':
        raise GitError('detached HEAD, pass --branch explicitly')
    return branch


def is_ancestor(old, new, root=ROOT):
    """True when `old` is reachable from `new` (a pack can then apply fast)."""
    proc = subprocess.run(
        ['git', 'merge-base', '--is-ancestor', old, new],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode not in (0, 1):
        raise GitError('git merge-base failed: %s' % (
            proc.stderr.decode('utf-8', 'replace').strip()))
    return proc.returncode == 0


def object_count(old, new, root=ROOT):
    """Number of git objects the pack must carry."""
    out = git('rev-list', '--objects', new, '--not', old, root=root)
    return len([line for line in out.decode('utf-8').splitlines() if line.strip()])


def build_pack(new, old, work_dir, root=ROOT):
    """Write pack-<new>.pack/.idx holding only objects new has over old."""
    base = os.path.join(work_dir, 'pack')
    git(
        'pack-objects', '--revs', '--index-version=2', base,
        input=('^%s\n%s\n' % (old, new)).encode('ascii'),
        root=root,
    )
    produced = [name for name in os.listdir(work_dir) if name.startswith('pack-')]
    pack = [n for n in produced if n.endswith('.pack')]
    idx = [n for n in produced if n.endswith('.idx')]
    if len(pack) != 1 or len(idx) != 1:
        raise GitError('git pack-objects produced %s' % produced)

    pack_path = os.path.join(work_dir, 'pack-%s.pack' % new)
    idx_path = os.path.join(work_dir, 'pack-%s.idx' % new)
    os.replace(os.path.join(work_dir, pack[0]), pack_path)
    os.replace(os.path.join(work_dir, idx[0]), idx_path)
    # git writes packs read-only; Windows cannot delete them otherwise.
    for path in (pack_path, idx_path):
        os.chmod(path, 0o644)
    for name in produced:
        leftover = os.path.join(work_dir, name)
        if os.path.exists(leftover):
            os.chmod(leftover, 0o644)
            os.remove(leftover)
    return pack_path, idx_path


def verify_pack(idx_path, root=ROOT):
    """Let git read the pair back; rejects truncated or foreign pack files."""
    git('verify-pack', '-v', idx_path, root=root)


def write_zip(path, members):
    """Write a reproducible zip from [(archive name, bytes)]."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as z:
        for name, data in members:
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)


def build(tag, commit=None, previous=None, previous_commit=None,
          branch=None, dist=DIST, root=ROOT):
    """Build the pack zip and latest.json.

    Returns:
        dict | None: build info, or None when there is no previous tag.
    """
    if not TAG_RE.match(tag or ''):
        raise GitError('invalid tag: %r' % (tag,))
    if not branch:
        branch = current_branch(root=root)
    if not TAG_RE.match(branch):
        raise GitError('invalid branch: %r' % (branch,))
    new = resolve_commit(commit or tag, root=root)

    old_tag = previous
    if previous_commit:
        old = resolve_commit(previous_commit, root=root)
        if not old_tag:
            old_tag = describe_previous(tag, root=root)
    elif previous:
        old = resolve_commit(previous, root=root)
    else:
        old_tag = describe_previous(tag, root=root)
        if not old_tag:
            print('git-over-cdn : no previous tag for %s, skipped' % tag)
            return None
        old = resolve_commit(old_tag, root=root)

    if old == new:
        print('git-over-cdn : %s is the same commit as its previous tag, skipped' % tag)
        return None
    if not is_ancestor(old, new, root=root):
        raise GitError('previous tag %s is not an ancestor of %s' % (old_tag, tag))

    count = object_count(old, new, root=root)
    if count == 0:
        print('git-over-cdn : no new git objects in %s, skipped' % tag)
        return None

    if not os.path.isdir(dist):
        os.makedirs(dist)
    work = tempfile.mkdtemp(prefix='.goc-', dir=dist)
    try:
        pack_path, idx_path = build_pack(new, old, work, root=root)
        verify_pack(idx_path, root=root)
        with open(pack_path, 'rb') as f:
            pack_data = f.read()
        with open(idx_path, 'rb') as f:
            idx_data = f.read()
    finally:
        shutil.rmtree(work, ignore_errors=True)

    zip_name = 'AlGS-%s-gitovercdn.zip' % tag
    zip_path = os.path.join(dist, zip_name)
    write_zip(zip_path, [
        ('pack-%s.pack' % new, pack_data),
        ('pack-%s.idx' % new, idx_data),
    ])
    with open(zip_path, 'rb') as f:
        data = f.read()

    info = {
        'schema': SCHEMA,
        'tag': tag,
        'commit': new,
        'previous_tag': old_tag,
        'previous_commit': old,
        'branch': branch,
        'pack': zip_name,
        'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'object_count': count,
    }
    latest_path = os.path.join(dist, 'latest.json')
    with open(latest_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(info, indent=2, sort_keys=True) + '\n')

    print('git-over-cdn : %s -> %s, %d objects, %s (%.1f MB)' % (
        old_tag, tag, count, zip_name, len(data) / 1024.0 / 1024))
    info['pack_path'] = zip_path
    info['latest_path'] = latest_path
    return info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', required=True, help='release tag, e.g. v1.69.0')
    parser.add_argument('--commit', help='commit to package (defaults to the tag)')
    parser.add_argument('--previous', help='previous tag (defaults to git describe)')
    parser.add_argument('--previous-commit', help='previous commit id')
    parser.add_argument('--branch', help='branch the pack is for (defaults to the current branch)')
    parser.add_argument('--dist', default=DIST, help='output directory')
    args = parser.parse_args()
    build(
        args.tag,
        commit=args.commit,
        previous=args.previous,
        previous_commit=args.previous_commit,
        branch=args.branch,
        dist=args.dist,
    )


if __name__ == '__main__':
    main()
