# `demo-diagram` · 官方最小 `artifact.type@v1` 流程图产物示例插件

`demo-diagram` 是幽篁（Verdor）产物子系统（`design/0071`、`spec/0005` §4.3）的最小开放产物类型插件参考实现，示范外部 gRPC 子进程插件如何注册自定义产物类型 `diagram`（流程图）并与宿主安全交互：

- **开放产物类型扩展（`artifact.type@v1`）**：
  - 在 `manifest.json` 通过 `camelCase` 字段 `artifactTypes[]` 注册 `typeName: "diagram"`（入口文件 `diagram.mmd`、`formatVersion: 1`、`viewer: { kind: "sdui" }`）；
  - 实现 `GetArtifactTypeGuidance` 渐进式披露 Mermaid 写作规范与按需参考页（`flowchart`、`sequence`），不污染常驻对话上下文；
  - 实现 `ValidateArtifact` 校验入口文件 `diagram.mmd` 存在、为合法 UTF-8 且包含有效 Mermaid 声明头与闭合子图；
  - 实现 `DiffArtifact` 计算版本间行级与节点级语义差异；
  - 实现 `MigrateArtifact`（兼容旧版 `v0 -> v1` 规范化并在不支持目标版本时安全保留旧版）与 `ExportArtifact`（返回 `blob_sha256`、`mime_type` 与建议文件名）。
- **声明式跨端预览（`ui.sdui@v1` + `host.artifact@v1`）**：
  - 遵循最小权限原则，显式申请 `artifact:read`（读取产物版本与分片）与 `artifact:write`（导出 Markdown 时经 `UploadBlobChunk` 写入导出产物 Blob），遵守 Default-Deny 敏感权限门禁；
  - 响应标准产物视图标识 `view_id = "artifact:<artifact_id>@v<version>"`，通过全 Unary 宿主回调 `host.Artifact().GetScopedArtifactVersion` 与 `ReadBlobChunk` 分片读取 `diagram.mmd` 并构建纯语义 Token 的 SDUI 预览卡片（零硬编码色值）；
  - 当插件被停用或卸载时，宿主自动降级展示历史产物的原始文件清单与源码预览。

## 构建与本地安装

```bash
mkdir -p ~/.verdor/daemon/plugins/demo-diagram/bin
CGO_ENABLED=0 go build -o ~/.verdor/daemon/plugins/demo-diagram/bin/plugin-server ./official/demo-diagram/cmd/plugin-server
cp official/demo-diagram/manifest.json ~/.verdor/daemon/plugins/demo-diagram/
cp -R official/demo-diagram/references ~/.verdor/daemon/plugins/demo-diagram/
```

## 运行单元测试

```bash
go test -v ./official/demo-diagram/...
```
