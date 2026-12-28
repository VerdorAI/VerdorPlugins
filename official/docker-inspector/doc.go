// Package main 实现幽篁（Verdor）官方 Docker 容器巡检参考插件（docker-inspector）。
//
// 本插件依据 spec/0005、design/0014 与 design/0037 构建，采用外部 go-grpc-plugins
// 独立子进程形态（runtime.kind = "grpc"），仅依赖 [pluginsdk] 与 [pluginv1] 开放契约，
// 不引入 VerdorDaemon 内部实现包。同目录 manifest.json 声明最小权限与双区市场清单元数据。
//
// # 能力清单与安全边界
//
// 本插件对外提供（provides）5 项开放能力并向宿主申请（uses）1 项受控能力：
//
//   - [pluginsdk.AbilityAITools]：暴露只读 list_containers（5 秒超时）与写操作
//     restart_container（静态声明 requiresApproval: true、15 秒超时，并通过
//     validateContainerName 与 "--" 参数终止符阻断前导短横线参数注入）；
//   - [pluginsdk.AbilityUIRightSide]：在右侧栏注册「Docker」槽位，启用 sheet-on-select（0.68 宽比）；
//   - [pluginsdk.AbilityUISDUI]：返回纯语义 Token 声明式容器统计与表格视图；
//   - [pluginsdk.AbilityUITuiCanvas]：为 VerdorCLI RustTUI 输出字符态容器巡检列表；
//   - [pluginsdk.AbilityBoardStatus]：向实况看板推送当前运行中容器计数（Docker 不可用时降级为 unavailable）；
//   - [pluginsdk.AbilityHostUiEffect]（uses，配套权限 ui:open_tab）：在重启容器成功后触发视图刷新与提示。
//
// # 编译与运行
//
// 从 VerdorPlugins 仓库根目录执行纯 Go 静态编译：
//
//	CGO_ENABLED=0 go build -o official/docker-inspector/bin/plugin-server ./official/docker-inspector
//
// 产物须由 VerdorDaemon 校验清单并注入 [pluginsdk.EnvMagicCookie] 后拉起；
// 直接在终端手动执行将因缺少握手魔术 Cookie 而退出并返回非零状态码。
package main
