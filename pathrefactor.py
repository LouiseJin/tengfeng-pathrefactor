import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional


DEFAULT_IGNORES = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "out",
    "coverage",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


def _utc_now_iso() -> str:
    # Python 3.14+ deprecates utcnow(); use timezone-aware UTC.
    return _dt.datetime.now(_dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _iter_files(root: Path, ignores: set[str]) -> Iterable[Path]:
    root = root.resolve()
    for p in root.rglob("*"):
        try:
            rel = p.relative_to(root)
        except Exception:
            continue
        if any(part in ignores for part in rel.parts):
            continue
        if p.is_file():
            yield p


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _dump_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class FrozenEntry:
    sha256: str
    path: str
    size: int
    mtime: float


def cmd_freeze(root: Path, out: Path, ignores: set[str]) -> int:
    root = root.resolve()
    entries: list[dict] = []
    for f in _iter_files(root, ignores):
        st = f.stat()
        entries.append(
            {
                "sha256": _sha256_file(f),
                "path": str(f.relative_to(root)).replace("\\", "/"),
                "size": int(st.st_size),
                "mtime": float(st.st_mtime),
            }
        )
    payload = {"generated_at": _utc_now_iso(), "root": str(root), "entries": entries}
    _dump_json(out, payload)
    print(f"[freeze] files={len(entries)} out={out}")
    return 0


def _index_by_sha(entries: list[dict]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = {}
    for e in entries:
        sha = e["sha256"]
        p = e["path"]
        idx.setdefault(sha, []).append(p)
    return idx


def cmd_map(new_root: Path, frozen: Path, out: Path, report: Path, ignores: set[str]) -> int:
    new_root = new_root.resolve()
    frozen_payload = _load_json(frozen)
    old_entries = frozen_payload.get("entries", [])

    old_by_sha = _index_by_sha(old_entries)
    new_entries: list[dict] = []
    for f in _iter_files(new_root, ignores):
        st = f.stat()
        new_entries.append(
            {
                "sha256": _sha256_file(f),
                "path": str(f.relative_to(new_root)).replace("\\", "/"),
                "size": int(st.st_size),
                "mtime": float(st.st_mtime),
            }
        )
    new_by_sha = _index_by_sha(new_entries)

    mapping: dict[str, str] = {}
    ambiguous: dict[str, dict] = {"old_multi": {}, "new_multi": {}, "many_to_many": {}}
    unmatched_old: list[str] = []
    unmatched_new: list[str] = []

    all_shas = set(old_by_sha.keys()) | set(new_by_sha.keys())
    for sha in sorted(all_shas):
        old_paths = old_by_sha.get(sha, [])
        new_paths = new_by_sha.get(sha, [])
        if not old_paths:
            unmatched_new.extend(new_paths)
            continue
        if not new_paths:
            unmatched_old.extend(old_paths)
            continue
        if len(old_paths) == 1 and len(new_paths) == 1:
            mapping[old_paths[0]] = new_paths[0]
            continue
        # Ambiguity handling
        if len(old_paths) > 1 and len(new_paths) == 1:
            ambiguous["old_multi"][sha] = {"old_paths": old_paths, "new_path": new_paths[0]}
        elif len(old_paths) == 1 and len(new_paths) > 1:
            ambiguous["new_multi"][sha] = {"old_path": old_paths[0], "new_paths": new_paths}
        else:
            ambiguous["many_to_many"][sha] = {"old_paths": old_paths, "new_paths": new_paths}

    _dump_json(out, {"generated_at": _utc_now_iso(), "new_root": str(new_root), "mapping": mapping})
    _dump_json(
        report,
        {
            "generated_at": _utc_now_iso(),
            "new_root": str(new_root),
            "frozen_root": frozen_payload.get("root"),
            "stats": {
                "old_entries": len(old_entries),
                "new_entries": len(new_entries),
                "mapped": len(mapping),
                "unmatched_old": len(unmatched_old),
                "unmatched_new": len(unmatched_new),
                "ambiguous_old_multi": len(ambiguous["old_multi"]),
                "ambiguous_new_multi": len(ambiguous["new_multi"]),
                "ambiguous_many_to_many": len(ambiguous["many_to_many"]),
            },
            "ambiguous": ambiguous,
            "unmatched_old_paths": unmatched_old,
            "unmatched_new_paths": unmatched_new,
        },
    )
    print(f"[map] mapped={len(mapping)} out={out} report={report}")
    return 0


def _parse_ext_list(ext_csv: str) -> set[str]:
    exts: set[str] = set()
    for raw in (ext_csv or "").split(","):
        s = raw.strip()
        if not s:
            continue
        if not s.startswith("."):
            s = "." + s
        exts.add(s.lower())
    return exts


def _is_probably_text(path: Path, max_bytes: int = 4096) -> bool:
    try:
        data = path.read_bytes()[:max_bytes]
    except Exception:
        return False
    if b"\x00" in data:
        return False
    return True


def _normalize_slashes(s: str) -> tuple[str, str]:
    return (s.replace("\\", "/"), s.replace("/", "\\"))


def _build_replace_pairs(
    mapping: dict[str, str],
    old_prefix: Optional[str],
    new_prefix: Optional[str],
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for old_rel, new_rel in mapping.items():
        old_rel_norm = old_rel.replace("\\", "/")
        new_rel_norm = new_rel.replace("\\", "/")

        if old_prefix is None and new_prefix is None:
            pairs.append((old_rel_norm, new_rel_norm))
            continue

        if old_prefix is None or new_prefix is None:
            raise ValueError("old_prefix 和 new_prefix 必须同时提供，或同时不提供。")

        # Join prefixes using OS semantics, then normalize to both slash styles for matching
        old_abs = str(Path(old_prefix) / Path(old_rel_norm))
        new_abs = str(Path(new_prefix) / Path(new_rel_norm))
        old_abs_fwd, old_abs_back = _normalize_slashes(old_abs)
        new_abs_fwd, new_abs_back = _normalize_slashes(new_abs)

        # Add both path spellings so we can match whichever is in code
        pairs.append((old_abs_fwd, new_abs_fwd))
        pairs.append((old_abs_back, new_abs_back))
        # Also match common escaped-backslash literals (e.g. "C:\\old\\path" in Python/JSON)
        if "\\" in old_abs_back:
            pairs.append((old_abs_back.replace("\\", "\\\\"), new_abs_back.replace("\\", "\\\\")))
    # Replace longer strings first to avoid partial overlap issues
    pairs.sort(key=lambda t: len(t[0]), reverse=True)
    return pairs


_QUOTED_RE = re.compile(r"""(?P<q>["'])(?P<body>.*?)(?P=q)""", re.DOTALL)


def _replace_in_quoted_literals(text: str, pairs: list[tuple[str, str]]) -> tuple[str, int]:
    total = 0

    def repl(m: re.Match) -> str:
        nonlocal total
        q = m.group("q")
        body = m.group("body")
        new_body = body
        for old, new in pairs:
            if old in new_body:
                c = new_body.count(old)
                new_body = new_body.replace(old, new)
                total += c
        return f"{q}{new_body}{q}"

    out = _QUOTED_RE.sub(repl, text)
    return out, total


def _backup_file(src: Path, root: Path, backup_dir: Path) -> Path:
    rel = src.relative_to(root)
    dst = backup_dir / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def cmd_replace(
    root: Path,
    mapping_path: Path,
    exts: set[str],
    ignores: set[str],
    old_prefix: Optional[str],
    new_prefix: Optional[str],
    backup_dir: Optional[Path],
    dry_run: bool,
) -> int:
    root = root.resolve()
    payload = _load_json(mapping_path)
    mapping: dict[str, str] = payload.get("mapping", payload)

    pairs = _build_replace_pairs(mapping, old_prefix, new_prefix)
    if not pairs:
        print("[replace] mapping 为空，无事可做。")
        return 0

    if backup_dir is not None:
        backup_dir = backup_dir.resolve()
        backup_dir.mkdir(parents=True, exist_ok=True)

    changed_files = 0
    total_repls = 0
    for f in _iter_files(root, ignores):
        if exts and f.suffix.lower() not in exts:
            continue
        if not _is_probably_text(f):
            continue

        try:
            text = f.read_text(encoding="utf-8")
            encoding_used = "utf-8"
        except UnicodeDecodeError:
            try:
                text = f.read_text(encoding="utf-8-sig")
                encoding_used = "utf-8-sig"
            except UnicodeDecodeError:
                # Skip unknown encodings to avoid corruption
                continue

        new_text, repls = _replace_in_quoted_literals(text, pairs)
        if repls <= 0 or new_text == text:
            continue

        changed_files += 1
        total_repls += repls
        if dry_run:
            print(f"[dry-run] {f} replacements={repls}")
            continue

        if backup_dir is not None:
            _backup_file(f, root, backup_dir)
        f.write_text(new_text, encoding=encoding_used, newline="")
        print(f"[updated] {f} replacements={repls}")

    print(f"[replace] changed_files={changed_files} total_replacements={total_repls} dry_run={dry_run}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pathrefactor",
        description=(
            "基于文件内容 SHA256 的路径映射与批量替换工具（语言无关） / "
            "Content-hash based path mapping & batch rewrite tool (language-agnostic)"
        ),
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_freeze = sub.add_parser(
        "freeze",
        help="冻结旧结构，生成 frozen_sha_map.json / Freeze old tree and generate frozen_sha_map.json",
    )
    p_freeze.add_argument(
        "--root",
        required=True,
        type=Path,
        help="旧项目根目录 / Old project root directory",
    )
    p_freeze.add_argument(
        "--out",
        required=True,
        type=Path,
        help="输出 JSON 路径 / Output JSON file path",
    )
    p_freeze.add_argument(
        "--ignore",
        default="",
        help="额外忽略目录名，逗号分隔（例如: .git,node_modules,dist）/ Extra directory names to ignore, comma separated",
    )

    p_map = sub.add_parser(
        "map",
        help="扫描新结构，对 frozen 生成 path_mapping.json / Scan new tree and build path_mapping.json from frozen data",
    )
    p_map.add_argument(
        "--root",
        required=True,
        type=Path,
        help="新项目根目录 / New project root directory",
    )
    p_map.add_argument(
        "--frozen",
        required=True,
        type=Path,
        help="freeze 生成的 JSON / JSON produced by `freeze`",
    )
    p_map.add_argument(
        "--out",
        required=True,
        type=Path,
        help="输出映射 JSON（old->new）/ Output mapping JSON (old->new)",
    )
    p_map.add_argument(
        "--report",
        required=True,
        type=Path,
        help="输出报告 JSON（冲突/未匹配）/ Output report JSON (conflicts/unmatched)",
    )
    p_map.add_argument(
        "--ignore",
        default="",
        help="额外忽略目录名，逗号分隔 / Extra directory names to ignore, comma separated",
    )

    p_replace = sub.add_parser(
        "replace",
        help="按映射批量替换代码中的路径字符串 / Batch-rewrite path strings in code according to mapping.json",
    )
    p_replace.add_argument(
        "--root",
        required=True,
        type=Path,
        help="代码扫描根目录（通常是新项目根）/ Root directory to scan (usually new project root)",
    )
    p_replace.add_argument(
        "--mapping",
        required=True,
        type=Path,
        help="map 生成的 JSON / JSON produced by `map`",
    )
    p_replace.add_argument(
        "--ext",
        default=".py,.js,.ts,.tsx,.jsx,.json,.md,.txt,.yaml,.yml,.toml,.ini,.env,.cfg",
        help="扫描的文件扩展名白名单，逗号分隔（留空表示不限制）/ Whitelist of file extensions to scan, comma separated (empty = no limit)",
    )
    p_replace.add_argument(
        "--ignore",
        default="",
        help="额外忽略目录名，逗号分隔 / Extra directory names to ignore, comma separated",
    )
    p_replace.add_argument(
        "--old-prefix",
        default=None,
        help="旧绝对路径前缀（用于把 old_rel 映射成旧绝对路径进行替换）/ Old absolute path prefix to build absolute old paths",
    )
    p_replace.add_argument(
        "--new-prefix",
        default=None,
        help="新绝对路径前缀（用于生成替换目标绝对路径）/ New absolute path prefix to build replacement paths",
    )
    p_replace.add_argument(
        "--backup-dir",
        default=None,
        type=Path,
        help="备份目录（默认不备份；建议设置为 .pathrefactor_backup）/ Backup directory (no backup by default; .pathrefactor_backup is recommended)",
    )
    p_replace.add_argument(
        "--dry-run",
        action="store_true",
        help="只预览改动，不落盘 / Preview changes only, do not write files",
    )

    return p


def main(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    ignores = set(DEFAULT_IGNORES)
    extra = set(s.strip() for s in (getattr(args, "ignore", "") or "").split(",") if s.strip())
    ignores |= extra

    try:
        if args.cmd == "freeze":
            return cmd_freeze(args.root, args.out, ignores)
        if args.cmd == "map":
            return cmd_map(args.root, args.frozen, args.out, args.report, ignores)
        if args.cmd == "replace":
            exts = _parse_ext_list(args.ext)
            return cmd_replace(
                root=args.root,
                mapping_path=args.mapping,
                exts=exts,
                ignores=ignores,
                old_prefix=args.old_prefix,
                new_prefix=args.new_prefix,
                backup_dir=args.backup_dir,
                dry_run=args.dry_run,
            )
    except ValueError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("[aborted]")
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

