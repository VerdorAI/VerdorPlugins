//go:build wasm

// Package main 实现 Verdor 单文件 WASM 沙箱参考插件（demo-wasm-plugin）。
//
// 本插件依据 spec/0005、design/0014、design/0015 与 design/0037 构建，
// 维护独立零依赖 Go 模块（official/demo-wasm-plugin/go.mod），以标准 Go wasip1/wasm
// 架构编译为单文件 wasm/plugin.wasm，运行在 VerdorDaemon 宿主内嵌的 wazero
// 零信任同进程沙箱（64 MiB 线性内存上限）中：不走 gRPC 通信，也不具备本地文件系统或任意网络访问权限。
//
// # 线性内存 ABI 与演示能力
//
// 本插件对外提供（provides）5 项开放能力（ai.tools@v1、ui.right_side@v1、ui.sdui@v1、
// link.card@v1、command.slash@v1）并向宿主申请（uses）4 项受控能力（host.http@v1、
// host.ui_effect@v1、host.storage@v1、host.events@v1；Default-Deny 权限为
// network:example.com、storage:own、events:turn）。插件与宿主通过 WASI 线性内存指针和
// 打包返回值 ((uint64(ptr) << 32) | uint64(len)) 交换 verdor.plugin.v1 Protobuf 字节负载：
//
//   - verdor_alloc / verdor_free：供宿主分配与回收请求/响应缓冲区的内存管理导出；
//   - verdor_call_tool（ai.tools@v1）：提供 summarize_text 文本统计工具，
//     在提供 fetchUrl 时通过宿主导入函数 verdor.host_http_fetch（host.http@v1）
//     经域名白名单（network:example.com）与 SSRF 防护代理发起 HTTP GET 请求；
//   - verdor_get_view / verdor_invoke_action（ui.sdui@v1）：构建零信任沙箱演示界面并处理交互动作；
//   - verdor_resolve_link_card（link.card@v1）：匹配 https://wasm.verdor.dev/notes/{noteId}
//     并解析返回对应的摘要型 LinkCard；
//   - verdor_on_event（host.events@v1）：非重入异步确认事件游标并经 verdor.host_emit_plugin_log 上报日志；
//   - verdor_list_slash_commands / verdor_invoke_slash_command（command.slash@v1）：
//     注册 ping 命令，通过 verdor.host_set_setting（host.storage@v1）写入私有设置并调用
//     verdor.host_update_event_subscription 订阅 events:turn。
//
// # 独立零依赖与零反射 Protobuf 线协议
//
// 为保证生成的单文件 plugin.wasm 体积精简并在 wazero 中维持毫秒级冷启动，
// 本模块保持零第三方依赖，直接提供轻量的无反射 Varint 与 Length-Delimited 字段编解码辅助函数，
// 严禁引入 google.golang.org/protobuf 反射运行时或外部依赖。
//
// # 编译与安装
//
// 在 official/demo-wasm-plugin 目录使用标准 Go 工具链直接编译为跨平台通用 WASM 模块
// （或在仓库根目录运行 make build-wasm）：
//
//	cd official/demo-wasm-plugin && GOOS=wasip1 GOARCH=wasm go build -buildmode=c-shared -ldflags="-s -w" -o wasm/plugin.wasm .
//	mkdir -p ~/.verdor/daemon/plugins
//	cp -R official/demo-wasm-plugin ~/.verdor/daemon/plugins/
package main
