# `github-bridge` · GitHub 协同桥（官方插件）

连接 GitHub Issue、Pull Request 与幽篁（Verdor）工作台：

- **只读与审批隔离**：`get_pull_request` 可直接检索 PR 状态；涉及写入的 `comment_issue` 强制声明 `requiresApproval: true`；
- **凭据与网络受控**：通过 `host.secret@v1` 读取插件命名空间下的 `github_token`，全部 API 请求经 `host.http@v1` 走 `api.github.com` 白名单与宿主 SSRF 防护；
- **LinkCard 自动增强**：匹配 `https://github.com/{owner}/{repo}/issues/{number}` 与 `/pull/{number}`。
