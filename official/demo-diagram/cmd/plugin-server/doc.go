// Package main 实现幽篁（Verdor）官方最小 artifact.type@v1 流程图示例插件（demo-diagram）。
//
// 本插件仅依赖 [pluginsdk] 与 [pluginv1] 开放契约，不引入 VerdorDaemon 内部实现包，
// 对齐中央工程文档 spec/0005 §4.3、design/0014、design/0037 与 design/0071 的开放产物类型契约。
//
// # 能力边界
//
//   - 提供（provides）：[pluginsdk.AbilityArtifactType]（注册 diagram 类型，入口文件 diagram.mmd）
//     与 [pluginsdk.AbilityUISDUI]（响应 view_id = "artifact:<artifact_id>@v<version>" 预览渲染）；
//   - 使用（uses）：[pluginsdk.AbilityHostArtifact]（严格全 Unary 分页读写，清单 Default-Deny 最小权限显式申请 artifact:read 与 artifact:write）。
//
// # 编译与运行
//
//	CGO_ENABLED=0 go build -o official/demo-diagram/bin/plugin-server ./official/demo-diagram/cmd/plugin-server
//
// 产物须由 VerdorDaemon 注入 [pluginsdk.EnvMagicCookie] 拉起，直接手动执行将返回非零退出码。
package main
