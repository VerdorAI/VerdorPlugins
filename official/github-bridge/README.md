# `github-bridge` · GitHub 协同桥（官方插件）

连接 GitHub Issue、Pull Request 与幽篁（Verdor）工作台：

- **只读与审批隔离**：`get_pull_request` 可直接检索 PR 状态；涉及写入的 `comment_issue` 强制声明 `requiresApproval: true`；
- **凭据与网络受控**：通过 `host.secret@v1` 读取插件命名空间下的 `github_token`，全部 API 请求经 `host.http@v1` 走 `api.github.com` 白名单与宿主 SSRF 防护；
- **最小权限与降级日志**：经 `host.git@v1` 读取授权仓库摘要与 Worktree 拓扑，经 `host.events@v1` 订阅 `events:workspace`，并在订阅降级时通过 `host.storage@v1`（`storage:own`）记录告警日志；
- **LinkCard 自动增强**：匹配 `https://github.com/{owner}/{repo}/issues/{number}` 与 `/pull/{number}`。
