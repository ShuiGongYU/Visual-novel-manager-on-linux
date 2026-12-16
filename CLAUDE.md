@AGENTS.md

## 子代理调度（仅本仓库）

- 只派一个子代理时，直接在 main 上改，不开 worktree
- 只有多个子代理并行改文件时，才各自使用 `isolation:"worktree"`
