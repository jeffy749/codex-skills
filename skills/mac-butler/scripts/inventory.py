#!/usr/bin/env python3
"""Read-only local directory inventory. No default scan root or cleanup operation."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import pwd
import stat
import re
import unicodedata
import sys

DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
DATALESS = getattr(stat, "SF_DATALESS", 0x40000000 if sys.platform == "darwin" else 0)
DEV = {"node_modules", ".venv", "venv", ".gradle", ".m2", ".npm", ".pnpm-store",
       ".build", "deriveddata", "coresimulator", "cellar", ".cargo", ".rustup",
       ".git", "pods", "__pycache__", "target", "site-packages", ".yarn"}
PRIVATE = {".ssh", ".gnupg", ".aws", ".kube", "keychains", ".codex", ".env",
           ".netrc", ".npmrc", ".pypirc", ".git-credentials", ".docker", ".secrets",
           ".zsh_sessions", ".bash_sessions", ".history", "cookies", "login data",
           "web data", "bookmarks", "local state", "history", "private keys",
           "known_hosts", "authorized_keys", "logins.json", "wallet.dat"}
PRIVATE_DIR = {"safari", "firefox", "chrome", "google chrome", "chromium", "microsoft edge",
               "brave-browser", "user data", "profiles", "arc", "vivaldi", "opera", "tor browser",
               "webkit", ".mozilla", "cookies", "mail", "mail downloads", "messages", "notes",
               "mobilesync", "addressbook", "calendars", "accounts", "contacts",
               "photos library", "saved application state", "chat archives", "telegram desktop",
               "wechat", "whatsapp", "signal", "thunderbird", "outlook", "passwords"}
PRIVATE_SUFFIX = (".photoslibrary", ".photolibrary", ".aplibrary", ".mbox", ".eml", ".emlx",
                  ".keychain", ".keychain-db", ".p12", ".pfx", ".p8", ".pem", ".key", ".kdbx",
                  ".ovpn", ".jks", ".mobileprovision", "_history", ".history")
SENSITIVE = re.compile(r"(?:^|[ ._-])(?:credentials?|secrets?|tokens?|passwords?|passwd|api[ _-]?key|"
                       r"private[ _-]?key|cookies?|id_(?:rsa|dsa|ecdsa|ed25519)|(?:browsing[ -])?history|"
                       r"login data|chat|messages|keychains?|auth|oauth)(?:$|[ ._-])")
EXPORTS = ("takeout", "googletakeout", "chatgptexport", "chatgptdata", "userdata", "dataexport",
           "personaldata", "exporteddata", "用户数据", "数据导出", "导出数据", "聊天记录", "个人数据",
           "chatgptconversations", "userexport", "accountdata", "accountexport", "privateexport")


def home_boundaries():
    # An isolated Codex session may set HOME to a temporary directory.
    homes = {Path.home().absolute()}
    try:
        homes.add(Path(pwd.getpwuid(os.getuid()).pw_dir).absolute())
    except KeyError:
        pass
    guards = []
    for home in homes:
        for anchor in {home, home.resolve()}:
            for path in (anchor, *anchor.parents):
                try:
                    guards.append(path.stat())
                except FileNotFoundError:
                    continue
    return tuple(guards)


def protected(info, guards):
    return any(os.path.samestat(info, guard) for guard in guards)


def excluded(name, info):
    name = unicodedata.normalize("NFKC", name).casefold()
    if stat.S_ISLNK(info.st_mode):
        return "symlink"
    if (getattr(info, "st_flags", 0) & DATALESS or name.endswith(".icloud")
            or name in {"cloudstorage", "mobile documents", "dropbox", "onedrive"}
            or name.startswith("onedrive - ")):
        return "cloud_or_placeholder"
    if stat.S_ISDIR(info.st_mode) and (
            name in PRIVATE_DIR or name.startswith(("com.apple.safari", "com.apple.mail",
              "com.apple.messages", "com.apple.imessage", "group.com.apple.mail",
              "com.google.chrome", "com.apple.notes", "group.com.apple.notes"))):
        return "private"
    compact = re.sub(r"[ ._-]+", "", name)
    if (name in PRIVATE or name.startswith((".env.", "conversations.json", "chat.html"))
            or name.endswith(PRIVATE_SUFFIX) or compact.startswith(EXPORTS) or SENSITIVE.search(name)):
        return "private"


@contextmanager
def directory(parts, parent=None, guards=()):
    """Do not resolve directory symlinks, even on the second pass for hashes."""
    fd = os.open("/", DIR) if parent is None else os.dup(parent)
    try:
        for part in parts:
            s = os.stat(part, dir_fd=fd, follow_symlinks=False)
            if excluded(part, s) or protected(s, guards) or not stat.S_ISDIR(s.st_mode):
                raise ValueError("目录链含链接、受保护项、云端项或非目录")
            nxt = os.open(part, DIR, dir_fd=fd)
            os.close(fd)
            fd = nxt
        yield fd
    finally:
        os.close(fd)


def version(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink


def digest(root, path, expected, stats, guards):
    *dirs, name = path.split("/")
    with directory(dirs, root, guards) as folder:
        def stable(s):
            return stat.S_ISREG(s.st_mode) and not excluded(name, s) and version(s) == expected
        if not stable(os.stat(name, dir_fd=folder, follow_symlinks=False)):
            raise ValueError("changed")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        try:
            if not stable(os.fstat(fd)):
                raise ValueError("changed")
            h, left = hashlib.sha256(), expected[2]
            while left:
                chunk = os.read(fd, min(left, 1024 * 1024))
                if not chunk:
                    raise ValueError("short read")
                left -= len(chunk)
                stats["bytes_read"] += len(chunk)
                h.update(chunk)
            if not stable(os.fstat(fd)) or not stable(os.stat(name, dir_fd=folder, follow_symlinks=False)):
                raise ValueError("changed")
            return h.digest()
        finally:
            os.close(fd)


def match_files(root, by_size, opts, skipped, guards):
    budget = opts.hash_mib * 1024**2
    stats = dict(bytes_read=0, verified_files=0, budget_bytes=budget, min_bytes=opts.min_bytes)
    matches = []
    for size, files in sorted(by_size.items(), reverse=True):
        if len(files) < 2:
            skipped["no_size_peer"] += 1
            continue
        groups = defaultdict(list)
        if size * 2 > budget - stats["bytes_read"]:
            skipped["budget"] += len(files)
            continue
        for path, ver in sorted(files):
            if size > budget - stats["bytes_read"]:
                skipped["budget"] += 1
                continue
            try:
                groups[digest(root, path, ver, stats, guards)].append(path)
                stats["verified_files"] += 1
            except (OSError, ValueError):
                skipped["unreadable_or_changed"] += 1
        for names in groups.values():
            if len(names) >= 2:
                matches.append(dict(paths=names[:opts.top], copies=len(names), bytes_each=size,
                                    extra_logical_bytes=size * (len(names) - 1)))
    matches.sort(key=lambda x: -x["extra_logical_bytes"])
    stats.update(group_count=len(matches), groups=matches[:opts.top], excluded_files=skipped,
                 extra_logical_bytes=sum(item["extra_logical_bytes"] for item in matches))
    return stats


def inventory(root, ancestors, opts):
    base = os.fstat(root)
    guards = home_boundaries()
    if protected(base, guards):
        raise ValueError("请指定具体的本地子目录，拒绝主目录及其上层目录")
    info = os.fstatvfs(root)
    volume = dict(total_bytes=info.f_blocks * info.f_frsize, available_bytes=info.f_bavail * info.f_frsize)
    seen, skipped, no_hash = {(base.st_dev, base.st_ino)}, Counter(), Counter()
    by_size = defaultdict(list)
    top, apps, dev, largest = Counter(), Counter(), Counter(), Counter()
    counts = dict(entries=0, unique_files=0, logical_bytes=0, allocated_bytes=0)
    truncated = False

    def walk(fd, path, app, tool, depth):
        nonlocal truncated
        with os.scandir(fd) as entries:
            for entry in entries:
                if counts["entries"] >= opts.limit:
                    truncated = True
                    return
                counts["entries"] += 1
                name = entry.name
                rel = path + "/" + name if path else name
                try:
                    s = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    why = excluded(name, s)
                    if why:
                        skipped[why] += 1
                        continue
                    if stat.S_ISDIR(s.st_mode) and protected(s, guards):
                        skipped["home_boundary"] += 1
                        continue
                    if s.st_dev != base.st_dev:
                        skipped["other_volume"] += 1
                        continue
                    key = (s.st_dev, s.st_ino)
                    if key in seen:
                        skipped["alias_or_hardlink"] += 1
                        continue
                    seen.add(key)
                    if stat.S_ISDIR(s.st_mode):
                        if depth >= 48:
                            skipped["depth_limit"] += 1
                            continue
                        with directory([name], fd, guards) as child:
                            now = os.fstat(child)
                            if (now.st_dev, now.st_ino) != key:
                                skipped["changed"] += 1
                                continue
                            walk(child, rel, app or (rel if name.lower().endswith(".app") else None),
                                 tool or (rel if name.lower() in DEV else None), depth + 1)
                        if truncated:
                            return
                        continue
                    if not stat.S_ISREG(s.st_mode):
                        skipped["special"] += 1
                        continue
                    size = s.st_size
                    counts["unique_files"] += 1
                    counts["logical_bytes"] += size
                    counts["allocated_bytes"] += s.st_blocks * 512
                    top[rel.partition("/")[0]] += size
                    largest[rel] = size
                    if app:
                        apps[app] += size
                    if tool:
                        dev[tool] += size
                    if opts.duplicates:
                        if app or tool:
                            no_hash["app_or_dev"] += 1
                        elif s.st_nlink > 1:
                            no_hash["hardlinked"] += 1
                        elif size < opts.min_bytes:
                            no_hash["below_minimum"] += 1
                        elif not s.st_blocks:
                            no_hash["no_local_blocks"] += 1
                        else:
                            by_size[size].append((rel, version(s)))
                except (ValueError, OSError):
                    skipped["unreadable_or_changed"] += 1

    walk(root, "", "." if any(x.endswith(".app") for x in ancestors) else None,
         "." if DEV.intersection(ancestors) else None, 0)

    def ranking(items):
        return [dict(path=p, logical_bytes=n) for p, n in items.most_common(opts.top)]
    result = dict(volume=volume, scanned=counts, entry_limit=opts.limit, limit_reached=truncated,
                  skipped=skipped, top_level=ranking(top), largest_files=ranking(largest),
                  applications=ranking(apps), development_candidates=ranking(dev),
                  duplicates=match_files(root, by_size, opts, no_hash, guards) if opts.duplicates else None,
                  reclaimable_bytes=None)
    return result


def bounded(maximum):
    def check(value):
        n = int(value)
        if not 1 <= n <= maximum:
            raise argparse.ArgumentTypeError(f"须在 1 至 {maximum} 之间")
        return n
    return check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="指定本地目录，拒绝主目录及其上层目录或带 .. 的路径")
    parser.add_argument("--duplicates", action="store_true", help="读取同尺寸候选文件做 SHA-256 比较")
    parser.add_argument("--limit", type=bounded(250000), default=50000, help="最多遍历条目数，默认 50000")
    parser.add_argument("--min-bytes", type=bounded(2**40), default=1048576, help="查重下限，默认 1 MiB")
    parser.add_argument("--hash-mib", type=bounded(16384), default=1024, help="总哈希读取上限，默认 1024 MiB")
    parser.add_argument("--top", type=bounded(50), default=10, help="每榜最多展示条目，默认 10")
    opts = parser.parse_args()
    path = opts.directory.expanduser().absolute()
    if len(path.parts) < 2 or ".." in path.parts or path == Path.home():
        parser.error("请指定具体的本地子目录，勿含 ..")
    try:
        with directory(path.parts[1:]) as root:
            data = inventory(root, {x.lower() for x in path.parts[1:]}, opts)
    except (OSError, ValueError) as err:
        parser.error(str(err))
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
