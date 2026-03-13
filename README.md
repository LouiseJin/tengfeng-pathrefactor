# pathrefactor

[English](README.en.md) | [中文](README.md)

基于文件内容 **SHA256 指纹** 的“旧路径→新路径”映射生成与批量替换小工具，适合在**大规模移动/重命名文件**后，快速修复项目里到处散落的硬编码路径（尤其是绝对路径字符串）。

## 解决的问题（痛点）

- 项目由 AI/脚本快速堆出来，目录结构扁平、混乱：`tool/`、`src/`、各种配置和脚本都堆在根目录，可读性差、学习成本高；
- 代码里到处是**硬编码绝对路径**或“写死的相对路径”，有的还深度嵌套在业务逻辑里；
- 想**按功能域 / 分层架构 / 业务流程**重组目录时，只要动一个文件，IDE/grep 很难完全、可靠地找出所有受影响的引用；
- 现有基于 AST / 语言特定的重构工具，要么只覆盖 `import` 语法，要么对“任意字符串里的路径”无能为力，要么需要复杂的工程配置。

**pathrefactor 做的事**：  
把“文件是谁”从“路径”改成“内容哈希”，先在旧工程里为每个文件打一个 SHA256 指纹，然后你（或 Agent）随意/按规则移动文件，最后在新工程里按哈希对齐旧路径和新路径，再批量重写代码里的路径字符串。

我们的优势：

- **语言和框架无关**：只看文件内容，不关心 import 语法、框架约定，代码、脚本、配置、文档里写死的路径都能纳入修复范围；
- **与人类/Agent 的工作方式兼容**：不管是你用 IDE 拖文件，还是 Agent 生成一整套“按功能/分层重组”的迁移方案，只要不改文件内容，本工具都能在事后自动对齐旧路径和新路径；
- **处理复杂拷贝场景但不乱改**：遇到同内容多文件拷贝时会生成详细报告，让人类/Agent 显式决策，而不是在多对多关系里瞎猜映射。

对 AI Agent 来说，本项目更像是一套**完整的“文件搬家 + 路径修复”基础设施**：  
- Agent 负责分析项目、规划新的目录结构并执行移动；  
- `pathrefactor` 负责提供 `freeze → map → replace` 这一整条流水线，用内容哈希在移动前后对齐路径，并自动修补代码里的引用。

推荐给 Agent 的标准三步调用顺序是：

1. **旧结构上运行 `freeze`**：在还没动目录之前，对旧项目根目录执行 `freeze`，生成 `frozen_sha_map.json`，记录“旧路径 → SHA256”；  
2. **执行目录重组**：Agent 按自己的规划（按功能域/分层/流程等）移动和重命名文件/文件夹，但不改文件内容；  
3. **新结构上运行 `map` + `replace`**：在新项目根目录执行 `map` 和 `replace`，用 SHA256 把“旧路径 → 新路径”对齐，再批量替换代码里的旧路径字符串。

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

## 作者 & 授权

- 作者：张腾峰（英文名 Louise）
- 概念与实现方案原创：基于文件内容 SHA256 的“冻结旧结构 → 调整目录结构 → 事后按哈希对齐并批量修复路径”的三步重构流程。

本项目以 **MIT License** 开源，个人和商业使用均免费，只需在再分发时保留版权与许可证声明。

