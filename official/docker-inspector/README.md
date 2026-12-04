# `docker-inspector` · Docker 容器巡检（官方插件）

面向本地开发与运维容器巡检场景的 `go-grpc-plugins` 官方插件：

- 调用宿主机 `docker` CLI 读取运行中与已停止容器列表（无须内嵌重型 Docker SDK 依赖）；
- 为桌面/Web/Mobile 提供声明式 SDUI 表格，为 `VerdorCLI`（RustTUI）提供 `ui.tui_canvas@v1` 字符画布；
- 向实况看板推送活跃容器数；`restart_container` 强制标记 `requiresApproval: true`。
