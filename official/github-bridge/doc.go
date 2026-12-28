// Package main 实现幽篁（Verdor）官方 GitHub 协同桥参考插件（github-bridge）。
//
// 本插件依据 spec/0005、design/0014、design/0015 与 design/0037 构建，采用外部 go-grpc-plugins
// 独立子进程形态（runtime.kind = "grpc"），仅依赖 [pluginsdk] 与 [pluginv1] 开放契约，
// 不引入 VerdorDaemon 内部实现包。所有对 GitHub API 的访问均经宿主代理（host.http@v1）
// 与隔离凭据（host.secret@v1）完成，绝不绕过宿主直连公网或读取宿主机密钥文件。
//
// # 能力清单与 Default-Deny 权限边界
//
// 本插件对外提供（provides）6 项开放能力并向宿主申请（uses）6 项受控能力：
//
//   - [pluginsdk.AbilityAITools]：提供只读 get_pull_request、受人工审批保护的写工具
//     comment_issue（requiresApproval: true）以及经 host.git@v1 读取本地仓库摘要的 inspect_local_git；
//     所有 owner/repo 参数均经 validateGitHubSlug 严格校验，阻断路径穿越与非法字符；
//   - [pluginsdk.AbilityUIRightSide] 与 [pluginsdk.AbilityUISDUI]：在右侧栏注册「GitHub」槽位
//     （sheet-on-select，0.70 宽比）并输出纯语义 Token 声明式说明视图；
//   - [pluginsdk.AbilityLinkCard]：匹配 github.com/{owner}/{repo}/(issues|pull)/{number} 生成参考型卡片；
//   - [pluginsdk.AbilityBoardStatus]：向实况看板推送插件就绪状态行；
//   - [pluginsdk.AbilityGitCommitMessage]：基于限长脱敏变更清单生成提交说明草稿，绝不直接触发提交；
//   - uses 能力：[pluginsdk.AbilityHostHTTP]、[pluginsdk.AbilityHostSecret]、[pluginsdk.AbilityHostUiEffect]、
//     [pluginsdk.AbilityHostGit]、[pluginsdk.AbilityHostStorage] 与 [pluginsdk.AbilityHostEvents]
//     （配套 Default-Deny 权限 network:api.github.com、secret:github_token、ui:open_tab、
//     git:status、git:diff、git:worktrees、storage:own、events:workspace；订阅降级时经 host.storage@v1 上报日志）。
//
// # 编译与运行
//
// 从 VerdorPlugins 仓库根目录执行纯 Go 静态编译：
//
//	CGO_ENABLED=0 go build -o official/github-bridge/bin/plugin-server ./official/github-bridge
//
// 产物须由 VerdorDaemon 校验清单并注入 [pluginsdk.EnvMagicCookie] 后拉起；
// 直接在终端手动执行将因缺少握手魔术 Cookie 而退出并返回非零状态码。
package main
