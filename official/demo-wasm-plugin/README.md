# `demo-wasm-plugin` · 官方 WASM 零信任沙箱参考模板

同步自 `VerdorDaemon/examples/plugins/demo-wasm-plugin`，以纯标准库 Go 编译为单文件 `wasip1/wasm`，运行于 `VerdorDaemon` 同进程 `wazero` 沙箱中：

- **零外部依赖、一次编译全平台通用**：macOS / Linux / Windows 共用同一份 `wasm/plugin.wasm`；
- **零反射 Protobuf 线协议**：直接通过 `verdor_alloc` / `verdor_free` 交换 `verdor.plugin.v1` 字节流；
- **受控外网白名单**：`summarize_text` 支持经宿主导入函数 `verdor.host_http_fetch` 发起代理 GET 请求，严格受 `permissions: ["network:example.com"]` 与 SSRF 防护限制。

## 编译与本地安装

```bash
make build-wasm
mkdir -p ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm
cp official/demo-wasm-plugin/manifest.json ~/.verdor/daemon/plugins/demo-wasm-plugin/
cp dist/demo-wasm-plugin/plugin.wasm ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm/plugin.wasm
```
