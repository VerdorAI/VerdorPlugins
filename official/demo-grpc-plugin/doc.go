// Package main 实现 Verdor gRPC 外部参考插件（demo-grpc-plugin）。
//
// 本示例依据 spec/0005、design/0014、design/0015 与 design/0037 构建，仅依赖 [pluginsdk]
// 与 [pluginv1] 开放契约，不引入 VerdorDaemon 内部实现包，展示如何编写独立运行的多能力外部子进程插件。
// 同目录下的 manifest.json 定义插件元数据、Default-Deny 权限声明与市场清单，ui/index.html
// 演示桌面端受限 iframe 视图如何响应宿主主题与动效变量注入。
//
// # 演示能力清单
//
// 本插件对外提供（provides）8 项开放能力并向宿主申请（uses）5 项受控能力：
//
//   - [pluginsdk.AbilityAITools]：暴露只读 list_tasks 与需人工审批的 create_task 两个 AI 工具；
//   - [pluginsdk.AbilityUIRightSide]：在右侧栏注册「Demo 工作台」并启用 sheet-on-select（0.65 宽比）；
//   - [pluginsdk.AbilityUISDUI]：返回声明式任务看板文档并响应行选中与底部新增按钮动作；
//   - [pluginsdk.AbilityUIIframe]：挂载静态 HTML 页面，消费宿主注入的主题 CSS 变量并发送引用消息；
//   - [pluginsdk.AbilityUITuiCanvas]：为 RustTUI 渲染终端字符列表并支持上下键 dirty_rows 行级差分；
//   - [pluginsdk.AbilityLinkCard]：匹配并解析 https://demo.verdor.dev/tasks/{taskId} 链接卡片；
//   - [pluginsdk.AbilityBoardStatus]：向实况看板推送开放任务数状态行；
//   - [pluginsdk.AbilityCommandSlash]：注册 /demo-grpc-plugin:tasks 斜杠命令并写入插件私有设置；
//   - uses 能力：[pluginsdk.AbilityHostSecret]、[pluginsdk.AbilityHostSession]、[pluginsdk.AbilityHostUiEffect]、
//     [pluginsdk.AbilityHostStorage] 与 [pluginsdk.AbilityHostEvents]
//     （create_task 经 [pluginsdk.HostClient.EmitUiEffect] 推送视图补丁与打开 Tab，握手期订阅 events:turn）。
//
// # 编译与安装
//
// 从 VerdorPlugins 仓库根目录执行纯 Go 静态编译并将完整插件目录拷贝至全局插件目录：
//
//	CGO_ENABLED=0 go build -o official/demo-grpc-plugin/bin/plugin-server ./official/demo-grpc-plugin
//	mkdir -p ~/.verdor/daemon/plugins
//	cp -R official/demo-grpc-plugin ~/.verdor/daemon/plugins/
//
// # 运行边界
//
// 编译产物需由 VerdorDaemon 校验清单并注入 [pluginsdk.EnvMagicCookie] 后拉起，
// 直接在终端手动执行将因缺少握手魔术 Cookie 而退出并返回非零状态码。
package main
