# claude-jsonl-to-md

一个可直接放入 Codex skill 目录的 skill，用来把工作区内某个 Claude Code 对话 `.jsonl` 文件转换成可阅读的 Markdown 记录 `claude-history.md`。

## 仓库结构

- `SKILL.md`：skill 触发描述与执行流程
- `agents/openai.yaml`：Codex UI 元数据
- `scripts/claude_jsonl_to_md.py`：实际转换脚本
- `sample.jsonl`：本仓库内的测试样例

## 适用场景

- 想把某次 Claude Code 对话导出成 Markdown
- 想在提交到 GitHub 前尽量避免把本机绝对路径写进导出结果
- 想让 Codex 直接复用现成脚本，而不是每次现场重写转换逻辑

## 典型用法

在目标工作区根目录让 Codex 使用这个 skill，并指定某个 `.jsonl` 文件：

```text
Use $claude-jsonl-to-md to convert `sample.jsonl` into `claude-history.md`.
```

脚本也可以直接运行：

```bash
python scripts/claude_jsonl_to_md.py sample.jsonl --workspace . --output claude-history.md
```

## 转换规则

- 输入：单个用户指定的 Claude Code 会话 `.jsonl`
- 输出：默认写入 `claude-history.md`
- 路径处理：
  - 工作区绝对路径会尽量改写为相对路径
  - home 目录绝对路径会改写为 `~`
  - 工作区编码路径会改写为通用的 `workspace`
- 内容处理：
  - 保留用户、助手、工具调用、工具结果
  - 跳过 `isMeta`、`system`、`summary` 之类噪声记录

## 安装说明

如果你通过 GitHub 仓库安装 skill，选择仓库根目录即可，因为 `SKILL.md` 位于根目录。
