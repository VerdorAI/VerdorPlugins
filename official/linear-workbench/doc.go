// Package main 实现幽篁（Verdor）官方 Linear 工作台双档界面参考插件（linear-workbench）。
//
// 本插件依据 spec/0005、design/0014、design/0015 与 design/0037 构建，采用外部 go-grpc-plugins
// 独立子进程形态（runtime.kind = "grpc"），仅依赖 [pluginsdk] 与 [pluginv1] 开放契约，
// 不引入 VerdorDaemon 内部实现包。桌面端优先加载同目录 ui/index.html 沙箱自定义界面（uiMode = "html"），
// 移动端与 RustTUI 自动降级消费声明式 SDUI 视图。
//
// 注意：本插件当前为离线演示参考实现，update_issue_state 写工具与 @linear:... 补全/解析均返回本地演示数据
// 并驱动宿主 UI 效果，尚未向 api.linear.app 发起真实 Linear GraphQL 外联请求；manifest.json 中的
// network:api.linear.app 与 secret:linear_api_key 为对接真实 API 时预留的权限声明。
//
// # 能力清单与 Default-Deny 权限边界
//
// 本插件对外提供（provides）7 项开放能力并向宿主申请（uses）8 项受控能力：
//
//   - [pluginsdk.AbilityAITools]：暴露需人工审批的 update_issue_state 工具（requiresApproval: true），
//     离线演示态下校验参数后经 [pluginsdk.HostClient.EmitUiEffect] 驱动右侧面板打开、刷新并返回模拟更新回执；
//   - [pluginsdk.AbilityUIRightSide]、[pluginsdk.AbilityUISDUI] 与 [pluginsdk.AbilityUIIframe]：
//     注册右侧栏「Linear」槽位（sheet-on-select，0.65 宽比），兼顾桌面端 iframe 与全端声明式回退；
//   - [pluginsdk.AbilityLinkCard]：匹配 linear.app/{workspace}/issue/{issueId} 并解析参考型卡片；
//   - [pluginsdk.AbilityCommandSlash]：注册 /linear-workbench:linear 斜杠命令，演示查询会话运行态
//     （GetRuntimeState）并通过 host.session_delivery@v1 执行 ENQUEUE 受控投递（无权限时降级为引用草稿）；
//   - [pluginsdk.AbilityContextMention]：提供 @linear:... 离线静态示例候选补全（LIN-101 / LIN-102）与插入前预览展开；
//   - uses 能力：[pluginsdk.AbilityHostHTTP]、[pluginsdk.AbilityHostSecret]、[pluginsdk.AbilityHostSession]、
//     [pluginsdk.AbilityHostUiEffect]、[pluginsdk.AbilityHostStorage]、[pluginsdk.AbilityHostSessionRead]、
//     [pluginsdk.AbilityHostSessionDelivery] 与 [pluginsdk.AbilityHostEvents]
//     （握手期订阅 events:delivery 与 events:turn，在回合落定后拉取会话 Recap 并写入私有存储）。
//
// # 编译与运行
//
// 从 VerdorPlugins 仓库根目录执行纯 Go 静态编译：
//
//	CGO_ENABLED=0 go build -o official/linear-workbench/bin/plugin-server ./official/linear-workbench
//
// 产物须由 VerdorDaemon 校验清单并注入 [pluginsdk.EnvMagicCookie] 后拉起；
// 直接在终端手动执行将因缺少握手魔术 Cookie 而退出并返回非零状态码。
package main
