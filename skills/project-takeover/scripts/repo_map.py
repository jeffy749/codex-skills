#!/usr/bin/env python3
"""Read-only, bounded project inventory on macOS/POSIX. No project imports."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import pwd
import re
import stat

STACK = {
    "Node/JS": "package.json", "Deno": "deno.json deno.jsonc", "Bun": "bunfig.toml",
    "Python": "pyproject.toml setup.py setup.cfg requirements.txt Pipfile environment.yml",
    "Go": "go.mod", "Rust": "Cargo.toml", "Ruby": "Gemfile", "PHP": "composer.json",
    "JVM/Android": "pom.xml build.gradle build.gradle.kts",
    "Swift/Apple": "Package.swift project.pbxproj Podfile", "Flutter/Dart": "pubspec.yaml",
    "C/C++": "CMakeLists.txt meson.build", "Elixir": "mix.exs",
}
MANIFEST = {file: stack for stack, names in STACK.items() for file in names.split()}
MARKERS = {
    "workspace": "pnpm-workspace.yaml lerna.json nx.json turbo.json go.work settings.gradle settings.gradle.kts",
    "lock": "package-lock.json npm-shrinkwrap.json yarn.lock pnpm-lock.yaml bun.lock bun.lockb uv.lock "
            "deno.lock poetry.lock Pipfile.lock pdm.lock go.sum Cargo.lock Gemfile.lock pubspec.lock Package.resolved "
            "composer.lock Podfile.lock",
    "toolchain": ".nvmrc .node-version .python-version .ruby-version .tool-versions rust-toolchain "
                 "rust-toolchain.toml global.json gradlew mvnw",
    "ci_build": ".gitlab-ci.yml Jenkinsfile Makefile Taskfile.yml justfile Dockerfile Containerfile "
                "compose.yml compose.yaml docker-compose.yml docker-compose.yaml",
    "schema": "schema.prisma schema.sql alembic.ini knexfile.js",
}
KIND = {name: kind for kind, names in MARKERS.items() for name in names.split()}
SKIP = set(("node_modules vendor deps _deps bower_components build dist out target bin-cache obj "
            "coverage generated __pycache__ venv env Pods DerivedData Library Temp Logs PackagesCache "
            "secrets credentials private-keys keys fixtures testdata").casefold().split())
DOCS = {"readme", "contributing", "architecture", "development", "getting-started", "setup", "agents"}
TESTS = {"test", "tests", "__tests__", "spec", "e2e", "androidTest"}
ENTRY = re.compile(r"(?:index|main|cli|server|app|manage|__main__|asgi|wsgi|page|layout|program|"
                   r"application|\w+Application|\w+App|AppDelegate|MainActivity|lib)\."
                   r"(?:html|py|rb|[cm]?[tj]sx?|go|rs|php|dart|java|kt|cs|swift|cpp|cc|c)", re.I)
TEST = re.compile(r"(^test_|[._](?:test|spec)\.|(?:Test|Tests)\.)")
FRAMEWORKS = set("next nuxt react vue svelte express fastify @nestjs/core vite webpack typescript "
                 "jest @playwright/test vitest electron react-native @angular/core".split())
MAX_JSON = 256 * 1024
MAX_PER_SECTION = 60
CODEX_MARKERS = re.compile(
    r"(?:^|/)(?:AGENTS(?:\.override)?\.md|SKILL\.md|agents/openai\.yaml|plugin\.json|"
    r"\.agents/plugins/marketplace\.json|\.codex/config\.toml|\.?mcp\.json|\.app\.json|hooks/hooks\.json)$"
)
CODEX_HIDDEN = re.compile(r"(?:^|/)\.(?:agents|codex|codex-plugin)(?=/|$)")


def allowed_path(path, name):
    """Only descend into known marker paths inside hidden Codex directories."""
    match = CODEX_HIDDEN.search(path)
    if match:
        rel = path[match.start():].lstrip("/")
        if rel in {".agents", ".agents/plugins", ".agents/plugins/marketplace.json",
                   ".codex", ".codex/config.toml", ".codex-plugin", ".codex-plugin/plugin.json"}:
            return True
        return bool(re.fullmatch(
            r"\.(?:agents|codex)/skills(?:/[^./][^/]*(?:/(?:SKILL\.md|agents(?:/openai\.yaml)?))?)?", rel
        ))
    return not name.startswith(".") or name in KIND or name in {".github", ".mcp.json", ".app.json"}


def protected_dirs():
    """Block the home, its ancestors and root by identity, not spelling."""
    homes = {Path.home().absolute()}
    try:
        homes.add(Path(pwd.getpwuid(os.getuid()).pw_dir).absolute())
    except KeyError:
        pass
    blocked = set()
    for home in homes:
        for anchor in {home, home.resolve()}:
            for path in (anchor, *anchor.parents):
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                blocked.add((info.st_dev, info.st_ino))
    return blocked


def open_root(root, flags, blocked):
    """Pin each component, forbidding intermediate as well as final links."""
    fd = os.open("/" if root.is_absolute() else ".", flags)
    try:
        for part in root.parts[int(root.is_absolute()):]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) in blocked:
            raise PermissionError("protected root")
        return fd
    except BaseException:
        os.close(fd)
        raise


def node_info(dirfd, info):
    """Only emit selected metadata, never shell commands or arbitrary values."""
    if info.st_size > MAX_JSON or info.st_nlink != 1:
        return {"metadata": "skipped-size-or-hardlink"}
    try:
        fd = os.open("package.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dirfd)
        with os.fdopen(fd, 'rb') as f:
            current = os.fstat(fd)
            if not stat.S_ISREG(current.st_mode) or not os.path.samestat(info, current):
                return {"metadata": "changed"}
            data = f.read(MAX_JSON + 1)
        if len(data) > MAX_JSON:
            return {"metadata": "oversize"}
        obj = json.loads(data.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            return {"metadata": "not-object"}
    except (OSError, ValueError, RecursionError):
        return {"metadata": "unreadable-or-invalid"}
    result = {}
    scripts = obj.get("scripts")
    if isinstance(scripts, dict):
        names = sorted(k for k, v in scripts.items() if isinstance(v, str) and
                       re.fullmatch(r"[a-zA-Z][\w:.-]{0,47}", k, re.ASCII))
        result["script_names"] = names[:32]
        if len(scripts) > len(names[:32]):
            result["omitted_script_names"] = len(scripts) - len(names[:32])
    deps = [obj.get(k) for k in ("dependencies", "devDependencies")]
    result["known_tools"] = sorted({name for d in deps if isinstance(d, dict) for name in d if name in FRAMEWORKS})
    if isinstance(obj.get("workspaces"), (dict, list)):
        result["workspace_marker"] = True
    pm = obj.get("packageManager")
    if isinstance(pm, str) and re.fullmatch(r"(?:npm|pnpm|yarn|bun)@[0-9.]+(?:\+sha\d+\.[0-9a-f]+)?", pm):
        result["package_manager"] = pm.split("+")[0][:36]
    return result


def inventory(root, max_depth, limit):
    report = defaultdict(list)
    skipped = Counter()
    seen = 0

    def add(key, path, details=None):
        if len(report[key]) >= MAX_PER_SECTION:
            skipped["over_cap_" + key] += 1
        else:
            report[key].append({"path": path, **details} if details else path)

    def visit(fd, prefix, depth):
        nonlocal seen
        names = []
        with os.scandir(fd) as entries:
            for ent in entries:
                if seen >= limit:
                    skipped["entry_limit"] += 1
                    break
                seen += 1
                names.append(ent.name)
        subdirs = []
        for name in sorted(names):
            path = prefix + name
            if not allowed_path(path, name):
                skipped["hidden"] += 1
                continue
            if name.casefold() in SKIP:
                skipped["excluded"] += 1
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                skipped["inaccessible"] += 1
                continue
            if stat.S_ISLNK(info.st_mode):
                skipped["links"] += 1
                continue
            if info.st_dev != device or getattr(info, "st_flags", 0) & 0x40000000:
                skipped["other_volume_or_dataless"] += 1
                continue
            if stat.S_ISDIR(info.st_mode):
                if (info.st_dev, info.st_ino) in blocked:
                    skipped["protected"] += 1
                    continue
                if name in TESTS:
                    add("tests", path + "/")
                if name.lower() in {"doc", "docs"}:
                    add("docs", path + "/")
                if name == "migrations":
                    add("schema", path + "/")
                if depth < max_depth:
                    subdirs.append((name, info))
                else:
                    skipped["depth_limit"] += 1
                continue
            if not stat.S_ISREG(info.st_mode):
                skipped["special"] += 1
                continue
            if CODEX_MARKERS.search(path):
                add("codex", path)
            stack = MANIFEST.get(name)
            if name.endswith((".csproj", ".fsproj", ".sln")):
                stack = ".NET"
            if stack:
                metadata = {}
                if name == "package.json" and len(report["manifests"]) < MAX_PER_SECTION:
                    metadata = node_info(fd, info)
                add("manifests", path, {"stack": stack, **metadata})
            if name in KIND:
                add(KIND[name], path)
            elif name.endswith((".yml", ".yaml")) and prefix.endswith(".github/workflows/"):
                add("ci_build", path)
            if Path(name).stem.casefold() in DOCS and Path(name).suffix.casefold() in {"", ".md", ".rst", ".txt", ".mdx"}:
                add("docs", path)
            if (TEST.search(name) and Path(name).suffix.casefold() in {
                    '.py', '.js', '.ts', '.jsx', '.tsx', '.mjs', '.cjs', '.java', '.kt', '.cs', '.cpp',
                    '.go', '.php', '.rb', '.dart', '.swift', '.rs', '.c', '.m', '.exs'}):
                add("tests", path)
            elif ENTRY.fullmatch(name) and not TESTS.intersection(prefix.split("/")):
                add("possible_entries", path)
        for name, info in subdirs:
            if seen >= limit:
                skipped["entry_limit"] += 1
                break
            try:
                sub = os.open(name, flags, dir_fd=fd)
                try:
                    if os.path.samestat(os.fstat(sub), info):
                        visit(sub, prefix + name + "/", depth + 1)
                    else:
                        skipped["changed"] += 1
                finally:
                    os.close(sub)
            except OSError:
                skipped["inaccessible"] += 1

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    blocked = protected_dirs()
    base = open_root(root, flags, blocked)
    try:
        device = os.fstat(base).st_dev
        visit(base, "", 0)
    finally:
        os.close(base)
    return {"mode": "static_only", "entries_examined": seen, "skipped": skipped, **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--depth", type=int, default=8, help="directory levels below root (0-20)")
    parser.add_argument("--limit", type=int, default=25000, help="max entries including skipped items (1-100000)")
    args = parser.parse_args()
    if not (0 <= args.depth <= 20 and 1 <= args.limit <= 100000):
        parser.error("--depth: 0–20; --limit: 1–100000")
    try:
        root = args.project.expanduser()
        if ".." in root.parts:
            parser.error("项目路径不能包含 ..，请指定目标目录的真实路径")
        result = inventory(root, args.depth, args.limit)
    except (OSError, RuntimeError) as err:
        parser.error("请指定可访问的真实项目目录，避开链接、主目录及其上级：" + type(err).__name__)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
