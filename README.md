# pathrefactor

基于文件内容 **SHA256 指纹** 的“旧路径→新路径”映射生成与批量替换小工具，适合在**大规模移动/重命名文件**后，快速修复项目里到处散落的硬编码路径（尤其是绝对路径字符串）。

## 快速开始

### 1) 冻结旧结构（生成哈希表）

```bash
python pathrefactor.py freeze --root "<旧项目根目录>" --out frozen_sha_map.json
```

### 2) 调整目录结构（移动/改名/重组目录，不要改文件内容）

你可以：

- **随意拖拽/重命名** 文件，只要不改文件内容即可；
- 或者按一定“规则”重组，例如：
  - 按**功能域**：`auth/`、`billing/`、`analytics/` 等；
  - 按**技术层次**：`app/`、`domain/`、`infra/`、`ui/` 等；
  - 按**流程阶段**：`ingest/`、`process/`、`export/` 等。

也可以把“怎么分层/分文件夹”的工作交给大模型（例如让它先读代码/README，再输出一个推荐的目录规划和批量移动方案），本工具只负责在你最终满意的新结构上，根据内容指纹自动对齐路径引用。

### 3) 扫描新结构并生成映射

```bash
python pathrefactor.py map --root "<新项目根目录>" --frozen frozen_sha_map.json --out path_mapping.json --report mapping_report.json
```

### 4) 按映射替换代码中的路径字符串

#### 情况 A：代码里写的是“项目内相对路径”

```bash
python pathrefactor.py replace --root "<新项目根目录>" --mapping path_mapping.json --backup-dir .pathrefactor_backup --dry-run
python pathrefactor.py replace --root "<新项目根目录>" --mapping path_mapping.json --backup-dir .pathrefactor_backup
```

#### 情况 B：代码里写的是“绝对路径”（常见于 Windows：`C:\\xxx\\yyy`）

把映射表的相对路径投射成绝对路径再替换：

```bash
python pathrefactor.py replace --root "<新项目根目录>" --mapping path_mapping.json ^
  --old-prefix "C:\\oldproj" --new-prefix "C:\\newproj" ^
  --backup-dir .pathrefactor_backup --dry-run
```

## 注意

- SHA256 在工程实践里可以视为“不会碰撞”，这里把“同内容多文件”视为正常的**复制文件**场景，而不是哈希碰撞；这类多对多关系会被写入 `mapping_report.json`，需要你根据语义人工决定要保留哪一条映射。
- 默认只在**引号字符串字面量**内替换，避免误伤（后续如需更激进模式可再加）。

