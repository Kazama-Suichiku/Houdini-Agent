---
name: memory-consolidate
description: Reflective cleanup pass over the long-term memory directories — merge duplicates, fix or delete stale facts, keep MEMORY.md indexes short and accurate. Use when the user asks to organise/clean memories, when a MEMORY.md index is near its 200-line/25KB limit, or when save_memory reports the index is full.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# 整理长期记忆

记忆目录与索引路径在系统上下文的「长期记忆」段里（全局 + 本项目两套，各有一个 `MEMORY.md`）。

## 步骤

1. **盘点**：`list_directory` 两个记忆目录；`read_file` 两个 `MEMORY.md`。
   - 索引里有、目录里没有的行 → 删掉该行。
   - 目录里有、索引里没有的文件 → 读一下，值得留就补一行索引，不值得就删文件。
2. **查重合并**：同一主题拆成多条的（看 name / description 相近的）
   → 把信息合并进最准确的那一条（`edit_file` 或 `save_memory` 同名更新），
   删除其余（`forget_memory`）。合并时保留每条里的 **Why** / **How to apply**。
3. **核实过时内容**：记忆里提到的文件路径、HDA、节点类型、项目约定——
   能核实的就核实（`glob_files` / `read_file` / `search_node_types`），
   已不成立的改正或删除；无法核实的保留，但不要编造。
4. **放对作用域**：`type: project` 应在本项目目录；用户偏好、反馈、外部资源放全局。
   放错的：在正确目录 `save_memory(scope=...)` 重建，再删旧的。
5. **压缩索引**：每行一句 `- [标题](file.md) — 钩子`，钩子 ≤ 150 字符，
   按主题分组排序；索引里只放指针，不放记忆内容本身。
6. **汇报**：列出合并 / 删除 / 修改了哪些记忆，以及仍存疑、需要用户确认的条目。

## 规则

- 不要删除用户明确要求记住、且仍然成立的内容。
- 不要把密钥、密码写进记忆；发现有就删掉并告诉用户。
- 每条记忆一个事实；一个文件里混了多件不相关的事就拆开。
