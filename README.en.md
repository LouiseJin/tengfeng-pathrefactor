# pathrefactor

[English](README.en.md) | [中文](README.md)

Content-hash-based tool to build an **old-path → new-path** mapping and batch-rewrite path strings after you have **moved/renamed a lot of files**.  
It is especially useful when your codebase is full of **hard-coded absolute paths**.

## Problems we solve

- Projects quickly assembled by AI/scripts often end up with a **flat, messy layout**: `tool/`, `src/`, scripts and configs all dumped in the root; hard to read and hard to learn.
- Code is full of **hard-coded absolute paths** or “baked-in” relative paths, sometimes deeply embedded in business logic.
- When you want to **reorganize by feature / layered architecture / business flow**, moving a single file can break many references, and IDE/grep cannot reliably find all of them.
- Existing AST- or language-specific refactoring tools:
  - focus on `import` / `require` syntax only,
  - do not cover arbitrary string literals that contain paths,
  - or require heavy project configuration.

**What pathrefactor does**:  
It changes the notion of “file identity” from *path* to *content hash*.  
We first compute a SHA256 fingerprint for every file in the old tree, then you (or an Agent) freely / systematically move files to a new structure, and finally we match old paths to new paths by content hash and batch-rewrite path strings in your code.

## Why this approach is nice

- **Language- and framework-agnostic**: we only look at file contents, not import syntax or framework conventions; code, scripts, config and even docs with hard-coded paths can be fixed.
- **Compatible with human & Agent workflows**: whether you drag files around in an IDE, or an Agent generates a full “reorganize by feature/layer/flow” migration plan, as long as file *contents* stay the same, this tool can later align old and new paths.
- **Handles complex copy scenarios without guessing**: when the same content exists at multiple paths, we generate a detailed report and let humans/Agents make explicit decisions instead of guessing in many-to-many cases.

For AI Agents, this project acts as a piece of **infrastructure for “file moving + path repair”**:

- The Agent analyzes the project, plans a new directory layout, and executes the moves.
- `pathrefactor` provides the `freeze → map → replace` pipeline, using content hashes to align paths *before and after* the move and automatically fix references.

Recommended 3-step call sequence for Agents:

1. **Run `freeze` on the old tree**: before touching the layout, run `freeze` on the old project root to produce `frozen_sha_map.json`, which records “old path → SHA256”.
2. **Perform the reorganization**: the Agent moves/renames files and folders according to its plan (by feature, layer, workflow, etc.), but does **not** change file contents.
3. **Run `map` + `replace` on the new tree**: on the new project root, run `map` and then `replace`, using SHA256 to build “old path → new path” and then batch-rewriting path strings in code.

## Quick start

### 1) Freeze the old tree

```bash
python pathrefactor.py freeze --root "<OLD_PROJECT_ROOT>" --out frozen_sha_map.json
```

### 2) Reorganize your project (move/rename, but do not edit contents)

You can:

- move/rename files arbitrarily, as long as you don’t change file contents; or
- reorganize with clear rules, for example:
  - **by feature**: `auth/`, `billing/`, `analytics/`, …
  - **by architecture layer**: `app/`, `domain/`, `infra/`, `ui/`, …
  - **by business flow**: `ingest/`, `process/`, `export/`, …

You can also delegate “how to group and where to move” to an AI Agent (e.g. let it read the code/README and generate a target layout + move plan).  
`pathrefactor` only cares about fixing all path references once you’re happy with the new structure.

### 3) Scan the new tree and build the mapping

```bash
python pathrefactor.py map --root "<NEW_PROJECT_ROOT>" --frozen frozen_sha_map.json --out path_mapping.json --report mapping_report.json
```

### 4) Rewrite paths according to the mapping

#### Case A: code uses project-relative paths

```bash
python pathrefactor.py replace --root "<NEW_PROJECT_ROOT>" --mapping path_mapping.json --backup-dir .pathrefactor_backup --dry-run
python pathrefactor.py replace --root "<NEW_PROJECT_ROOT>" --mapping path_mapping.json --backup-dir .pathrefactor_backup
```

#### Case B: code uses absolute paths (e.g. Windows `C:\\xxx\\yyy`)

Project-relative paths from `path_mapping.json` can be projected to absolute ones:

```bash
python pathrefactor.py replace --root "<NEW_PROJECT_ROOT>" --mapping path_mapping.json ^
  --old-prefix "C:\\oldproj" --new-prefix "C:\\newproj" ^
  --backup-dir .pathrefactor_backup --dry-run
```

## Notes

- In practice, SHA256 collisions can be ignored; seeing the same hash for multiple paths usually means **you copied the same file content**, not a hash collision.  
  These many-to-many cases are written into `mapping_report.json` for manual/Agent review instead of being guessed by the tool.
- By default we only rewrite **string literals in quotes**, to reduce the chance of accidental changes. A more aggressive mode can be added later if needed.

## Author & License

- Author: Zhang Tengfeng (English name: Louise)
- Original idea & design: a three-step refactoring flow based on file-content SHA256 — “freeze the old tree → reorganize the layout → align and fix paths afterwards via hashes”.

This project is released under the **MIT License**. Personal and commercial use are both free, as long as copyright and license notices are preserved in redistributions.

