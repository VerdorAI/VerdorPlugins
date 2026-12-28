package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
)

// ==============================
// 产物类型常量与 Mermaid 校验配置
// ==============================

const (
	diagramPluginID      = "demo-diagram" // 官方示例插件唯一标识
	diagramPluginVersion = "0.1.0"        // 示例插件语义化版本号
	diagramTypeName      = "diagram"      // 注册的自定义产物类型标识
	diagramFormatVersion = uint32(1)      // 当前支持的 diagram 格式版本号
	diagramEntryFile     = "diagram.mmd"  // 默认入口 Mermaid 源文件路径

	readBlobChunkSize  = uint32(256 * 1024) // 分页读取 CAS Blob 的单片上限（256 KiB）
	maxPreviewBytes    = 1024 * 1024        // SDUI 预览单次读取正文的安全上限（1 MiB）
	maxUploadChunkSize = 1024 * 1024        // host.artifact@v1 Unary 上传单片硬上限（1 MiB）
)

var (
	mermaidHeaderKeywords = map[string]string{
		"flowchart":          "流程图",
		"graph":              "流程图",
		"sequencediagram":    "时序图",
		"statediagram":       "状态图",
		"statediagram-v2":    "状态图",
		"classdiagram":       "类图",
		"classdiagram-v2":    "类图",
		"erdiagram":          "实体关系图",
		"gantt":              "甘特图",
		"pie":                "饼图",
		"mindmap":            "思维导图",
		"timeline":           "时间线",
		"gitgraph":           "分支提交图",
		"journey":            "用户旅程图",
		"quadrantchart":      "象限图",
		"requirementdiagram": "需求图",
		"c4context":          "架构上下文图",
		"c4container":        "容器架构图",
		"c4component":        "组件架构图",
		"c4dynamic":          "动态架构图",
		"c4deployment":       "部署架构图",
		"xychart-beta":       "坐标图表",
		"block-beta":         "块状图",
		"architecture-beta":  "系统架构图",
	}

	mermaidHeaderLabelsEN = map[string]string{
		"flowchart":          "Flowchart",
		"graph":              "Flowchart",
		"sequencediagram":    "Sequence Diagram",
		"statediagram":       "State Diagram",
		"statediagram-v2":    "State Diagram",
		"classdiagram":       "Class Diagram",
		"classdiagram-v2":    "Class Diagram",
		"erdiagram":          "ER Diagram",
		"gantt":              "Gantt Chart",
		"pie":                "Pie Chart",
		"mindmap":            "Mindmap",
		"timeline":           "Timeline",
		"gitgraph":           "Git Graph",
		"journey":            "User Journey",
		"quadrantchart":      "Quadrant Chart",
		"requirementdiagram": "Requirement Diagram",
		"c4context":          "C4 Context",
		"c4container":        "C4 Container",
		"c4component":        "C4 Component",
		"c4dynamic":          "C4 Dynamic",
		"c4deployment":       "C4 Deployment",
		"xychart-beta":       "XY Chart",
		"block-beta":         "Block Diagram",
		"architecture-beta":  "Architecture Diagram",
	}

	validFlowDirections = map[string]struct{}{
		"TD": {}, "TB": {}, "BT": {}, "RL": {}, "LR": {},
	}

	edgePattern        = regexp.MustCompile(`(-->|==>|-\.->|---|===|<-->|->>|-->>|->|-->|--x|--o|o--o|<\|--|--\|>|\*--|o--)`)
	nodeDefPattern     = regexp.MustCompile(`^([A-Za-z_][A-Za-z0-9_-]*)\s*[\[\(\{]`)
	edgeNodePattern    = regexp.MustCompile(`^([A-Za-z_][A-Za-z0-9_-]*)\b`)
	participantPattern = regexp.MustCompile(`^(?i)(?:participant|actor)\s+([A-Za-z_][A-Za-z0-9_-]*)`)
	subgraphPattern    = regexp.MustCompile(`^(?i)subgraph\s+(.+)$`)
)

// ==============================
// 插件主体与能力实现
// ==============================

// demoDiagramPlugin 同时实现 [pluginsdk.ArtifactTypeProvider] 与 [pluginsdk.ViewProvider]。
type demoDiagramPlugin struct{}

var (
	_ pluginsdk.ArtifactTypeProvider = (*demoDiagramPlugin)(nil)
	_ pluginsdk.ViewProvider         = (*demoDiagramPlugin)(nil)
)

func newDemoDiagramPlugin() *demoDiagramPlugin {
	return &demoDiagramPlugin{}
}

// ==============================
// 导出 ArtifactTypeProvider 实现（artifact.type@v1）
// ==============================

// GetArtifactTypeGuidance 渐进式披露 `diagram` 类型的 Mermaid 写作规范与可选参考页。
func (p *demoDiagramPlugin) GetArtifactTypeGuidance(
	_ context.Context,
	_ *pluginsdk.HostClient,
	req *pluginv1.GetArtifactTypeGuidanceRequest,
) (*pluginv1.GetArtifactTypeGuidanceResponse, error) {
	tName := strings.TrimSpace(req.GetTypeName())
	if tName != "" && !strings.EqualFold(tName, diagramTypeName) {
		return &pluginv1.GetArtifactTypeGuidanceResponse{
			Error: &pluginv1.PluginErrorInfo{
				Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
				Message: fmt.Sprintf("unknown artifact type %q", tName),
			},
		}, nil
	}

	en := isEnglishLocale(req.GetLocale())
	guidance := guidanceMarkdownZH
	if en {
		guidance = guidanceMarkdownEN
	}

	refName := strings.TrimSpace(req.GetReferenceName())
	var refMarkdown string
	if refName != "" {
		var ok bool
		refMarkdown, ok = lookupReferenceMarkdown(refName, en)
		if !ok {
			return &pluginv1.GetArtifactTypeGuidanceResponse{
				TypeName:         diagramTypeName,
				FormatVersion:    diagramFormatVersion,
				GuidanceMarkdown: guidance,
				Error: &pluginv1.PluginErrorInfo{
					Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
					Message: fmt.Sprintf("unknown diagram reference %q (available: flowchart, sequence)", refName),
				},
			}, nil
		}
	}

	return &pluginv1.GetArtifactTypeGuidanceResponse{
		TypeName:          diagramTypeName,
		FormatVersion:     diagramFormatVersion,
		GuidanceMarkdown:  guidance,
		ReferenceName:     refName,
		ReferenceMarkdown: refMarkdown,
	}, nil
}

// ValidateArtifact 校验 `diagram` 产物是否包含入口文件 `diagram.mmd` 以及合法 Mermaid 声明头与结构。
func (p *demoDiagramPlugin) ValidateArtifact(
	_ context.Context,
	_ *pluginsdk.HostClient,
	req *pluginv1.ValidateArtifactRequest,
) (*pluginv1.ValidateArtifactResponse, error) {
	en := isEnglishLocale(req.GetLocale())
	var issues []string

	if tName := strings.TrimSpace(req.GetTypeName()); tName != "" && !strings.EqualFold(tName, diagramTypeName) {
		issues = append(issues, fmt.Sprintf("unsupported artifact type %q (expected %q)", tName, diagramTypeName))
	}
	if fv := req.GetFormatVersion(); fv > diagramFormatVersion {
		issues = append(issues, fmt.Sprintf("unsupported diagram format version %d (max supported: %d)", fv, diagramFormatVersion))
	}

	var entry *pluginv1.PluginArtifactFile
	for _, f := range req.GetFiles() {
		if f == nil {
			continue
		}
		filePath := strings.TrimSpace(f.GetPath())
		if !isSafeRelativePath(filePath) {
			issues = append(issues, fmt.Sprintf("unsafe artifact file path %q", filePath))
			continue
		}
		if filePath == diagramEntryFile {
			entry = f
		}
	}

	if entry == nil {
		if en {
			issues = append(issues, "missing required entry file diagram.mmd")
		} else {
			issues = append(issues, "缺少必填入口文件 diagram.mmd")
		}
		return &pluginv1.ValidateArtifactResponse{Valid: false, Issues: issues}, nil
	}

	raw := entry.GetInlinePreview()
	if len(raw) == 0 {
		if entry.GetSizeBytes() == 0 {
			if en {
				issues = append(issues, "diagram.mmd must not be empty")
			} else {
				issues = append(issues, "diagram.mmd 内容不能为空")
			}
			return &pluginv1.ValidateArtifactResponse{Valid: false, Issues: issues}, nil
		}
		// 大文件仅提供摘要元数据而无内联预览时，仅放行路径与非空校验。
		return &pluginv1.ValidateArtifactResponse{Valid: len(issues) == 0, Issues: issues}, nil
	}

	if !utf8.Valid(raw) {
		if en {
			issues = append(issues, "diagram.mmd must be valid UTF-8 text")
		} else {
			issues = append(issues, "diagram.mmd 必须为合法 UTF-8 文本")
		}
		return &pluginv1.ValidateArtifactResponse{Valid: false, Issues: issues}, nil
	}

	issues = append(issues, validateMermaidSource(string(raw), en)...)
	return &pluginv1.ValidateArtifactResponse{
		Valid:  len(issues) == 0,
		Issues: issues,
	}, nil
}

// DiffArtifact 基于两个版本的真实文件内容计算行级与节点级语义差异。
func (p *demoDiagramPlugin) DiffArtifact(
	_ context.Context,
	_ *pluginsdk.HostClient,
	req *pluginv1.DiffArtifactRequest,
) (*pluginv1.DiffArtifactResponse, error) {
	fromMap := make(map[string]*pluginv1.PluginArtifactFile, len(req.GetFromFiles()))
	toMap := make(map[string]*pluginv1.PluginArtifactFile, len(req.GetToFiles()))
	pathSet := make(map[string]struct{})

	for _, f := range req.GetFromFiles() {
		if f != nil && strings.TrimSpace(f.GetPath()) != "" {
			fp := strings.TrimSpace(f.GetPath())
			fromMap[fp] = f
			pathSet[fp] = struct{}{}
		}
	}
	for _, f := range req.GetToFiles() {
		if f != nil && strings.TrimSpace(f.GetPath()) != "" {
			fp := strings.TrimSpace(f.GetPath())
			toMap[fp] = f
			pathSet[fp] = struct{}{}
		}
	}

	paths := make([]string, 0, len(pathSet))
	for fp := range pathSet {
		paths = append(paths, fp)
	}
	sort.Strings(paths)

	var entries []*pluginv1.PluginArtifactDiffEntry
	for _, fp := range paths {
		fromFile, hasFrom := fromMap[fp]
		toFile, hasTo := toMap[fp]

		switch {
		case !hasFrom && hasTo:
			if strings.HasSuffix(strings.ToLower(fp), ".mmd") && len(toFile.GetInlinePreview()) > 0 {
				entries = append(entries, diffMermaidSource(fp, "", string(toFile.GetInlinePreview()))...)
			} else {
				entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
					Path:         fp,
					ChangeKind:   "added",
					SectionLabel: "file",
					AfterExcerpt: truncateExcerpt(string(toFile.GetInlinePreview())),
				})
			}

		case hasFrom && !hasTo:
			if strings.HasSuffix(strings.ToLower(fp), ".mmd") && len(fromFile.GetInlinePreview()) > 0 {
				entries = append(entries, diffMermaidSource(fp, string(fromFile.GetInlinePreview()), "")...)
			} else {
				entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
					Path:          fp,
					ChangeKind:    "removed",
					SectionLabel:  "file",
					BeforeExcerpt: truncateExcerpt(string(fromFile.GetInlinePreview())),
				})
			}

		default:
			if fromFile.GetBlobSha256() != "" &&
				fromFile.GetBlobSha256() == toFile.GetBlobSha256() &&
				bytes.Equal(fromFile.GetInlinePreview(), toFile.GetInlinePreview()) {
				continue
			}
			if strings.HasSuffix(strings.ToLower(fp), ".mmd") &&
				(len(fromFile.GetInlinePreview()) > 0 || len(toFile.GetInlinePreview()) > 0) {
				entries = append(entries, diffMermaidSource(fp, string(fromFile.GetInlinePreview()), string(toFile.GetInlinePreview()))...)
				continue
			}
			if !bytes.Equal(fromFile.GetInlinePreview(), toFile.GetInlinePreview()) ||
				fromFile.GetBlobSha256() != toFile.GetBlobSha256() ||
				fromFile.GetSizeBytes() != toFile.GetSizeBytes() {
				entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
					Path:          fp,
					ChangeKind:    "modified",
					SectionLabel:  "file",
					BeforeExcerpt: truncateExcerpt(string(fromFile.GetInlinePreview())),
					AfterExcerpt:  truncateExcerpt(string(toFile.GetInlinePreview())),
				})
			}
		}
	}

	return &pluginv1.DiffArtifactResponse{Entries: entries}, nil
}

// MigrateArtifact 执行旧版格式向当前格式版本的逐级非破坏性迁移；
// 当目标版本不受支持时返回 Migrated=false 并保留原格式版本。
func (p *demoDiagramPlugin) MigrateArtifact(
	_ context.Context,
	_ *pluginsdk.HostClient,
	req *pluginv1.MigrateArtifactRequest,
) (*pluginv1.MigrateArtifactResponse, error) {
	if tName := strings.TrimSpace(req.GetTypeName()); tName != "" && !strings.EqualFold(tName, diagramTypeName) {
		return &pluginv1.MigrateArtifactResponse{
			Migrated:         false,
			NewFormatVersion: req.GetFromFormatVersion(),
			FailureReason:    fmt.Sprintf("unsupported artifact type %q", tName),
		}, nil
	}

	fromVer := req.GetFromFormatVersion()
	toVer := req.GetToFormatVersion()
	if toVer == 0 {
		toVer = diagramFormatVersion
	}

	if fromVer == diagramFormatVersion && toVer == diagramFormatVersion {
		return &pluginv1.MigrateArtifactResponse{
			Migrated:         false,
			NewFormatVersion: diagramFormatVersion,
		}, nil
	}

	// 支持历史 v0 规范化迁移至 v1：统一换行符为 LF 并将遗留单文件 .mmd 归一为 diagram.mmd。
	if fromVer == 0 && toVer == diagramFormatVersion {
		if len(req.GetFiles()) == 0 {
			return &pluginv1.MigrateArtifactResponse{
				Migrated:         false,
				NewFormatVersion: fromVer,
				FailureReason:    "no files provided for v0 to v1 migration",
			}, nil
		}
		hasDiagramEntry := false
		for _, f := range req.GetFiles() {
			if f != nil && strings.TrimSpace(f.GetPath()) == diagramEntryFile {
				hasDiagramEntry = true
				break
			}
		}
		outFiles := make([]*pluginv1.PluginArtifactFileInput, 0, len(req.GetFiles()))
		renamedLegacy := false
		for _, f := range req.GetFiles() {
			if f == nil {
				continue
			}
			targetPath := strings.TrimSpace(f.GetPath())
			if !hasDiagramEntry && !renamedLegacy && strings.HasSuffix(strings.ToLower(targetPath), ".mmd") {
				targetPath = diagramEntryFile
				renamedLegacy = true
			}
			content := bytes.ReplaceAll(f.GetInlinePreview(), []byte("\r\n"), []byte("\n"))
			mimeType := strings.TrimSpace(f.GetMimeType())
			if mimeType == "" && strings.HasSuffix(strings.ToLower(targetPath), ".mmd") {
				mimeType = "text/vnd.mermaid"
			}
			in := &pluginv1.PluginArtifactFileInput{
				Path:     targetPath,
				MimeType: mimeType,
			}
			if len(content) > 0 {
				in.InlineContent = content
			} else {
				in.BlobSha256 = f.GetBlobSha256()
			}
			outFiles = append(outFiles, in)
		}
		return &pluginv1.MigrateArtifactResponse{
			Migrated:         true,
			NewFormatVersion: diagramFormatVersion,
			Files:            outFiles,
		}, nil
	}

	return &pluginv1.MigrateArtifactResponse{
		Migrated:         false,
		NewFormatVersion: fromVer,
		FailureReason:    fmt.Sprintf("unsupported diagram migration from v%d to v%d (current formatVersion is %d)", fromVer, toVer, diagramFormatVersion),
	}, nil
}

// ExportArtifact 将流程图产物导出为 `.mmd` 源码或 `.md` 包裹文档，
// 大对象经全 Unary `host.Artifact().UploadBlobChunk` 落盘后仅返回 `blob_sha256`、`mime_type` 与建议文件名。
func (p *demoDiagramPlugin) ExportArtifact(
	ctx context.Context,
	host *pluginsdk.HostClient,
	req *pluginv1.ExportArtifactRequest,
) (*pluginv1.ExportArtifactResponse, error) {
	if tName := strings.TrimSpace(req.GetTypeName()); tName != "" && !strings.EqualFold(tName, diagramTypeName) {
		return &pluginv1.ExportArtifactResponse{
			Error: &pluginv1.PluginErrorInfo{
				Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_INVALID_ARGUMENT,
				Message: fmt.Sprintf("unsupported artifact type %q", tName),
			},
		}, nil
	}

	entry := findDiagramEntry(req.GetFiles())
	if entry == nil {
		return &pluginv1.ExportArtifactResponse{
			Error: &pluginv1.PluginErrorInfo{
				Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
				Message: "diagram.mmd not found in artifact files",
			},
		}, nil
	}

	format := strings.ToLower(strings.TrimSpace(req.GetExportFormat()))
	if format == "" {
		format = "mmd"
	}

	switch format {
	case "mmd", "mermaid":
		filename := buildExportFilename(req.GetArtifactId(), req.GetVersion(), "mmd")
		// 若入口文件已在 CAS 中具备 blob_sha256，可直接复用零额外写权限开销。
		if sha := strings.TrimSpace(entry.GetBlobSha256()); sha != "" {
			sz := entry.GetSizeBytes()
			if sz == 0 {
				sz = uint64(len(entry.GetInlinePreview()))
			}
			return &pluginv1.ExportArtifactResponse{
				BlobSha256:        sha,
				MimeType:          "text/vnd.mermaid",
				SuggestedFilename: filename,
				SizeBytes:         sz,
			}, nil
		}
		if len(entry.GetInlinePreview()) == 0 {
			return &pluginv1.ExportArtifactResponse{
				Error: &pluginv1.PluginErrorInfo{
					Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_INVALID_ARGUMENT,
					Message: "diagram.mmd has neither blob_sha256 nor inline content",
				},
			}, nil
		}
		sha, sz, errInfo := uploadBlobChunks(ctx, host, entry.GetInlinePreview())
		if errInfo != nil {
			return &pluginv1.ExportArtifactResponse{Error: errInfo}, nil
		}
		return &pluginv1.ExportArtifactResponse{
			BlobSha256:        sha,
			MimeType:          "text/vnd.mermaid",
			SuggestedFilename: filename,
			SizeBytes:         sz,
		}, nil

	case "md", "markdown":
		raw, errInfo := readArtifactFileBytes(ctx, host, req.GetArtifactId(), entry, maxPreviewBytes)
		if errInfo != nil {
			return &pluginv1.ExportArtifactResponse{Error: errInfo}, nil
		}
		var b strings.Builder
		if isEnglishLocale(req.GetLocale()) {
			fmt.Fprintf(&b, "# Diagram (v%d)\n\n```mermaid\n", maxVersion(req.GetVersion()))
		} else {
			fmt.Fprintf(&b, "# 流程图（第 %d 版）\n\n```mermaid\n", maxVersion(req.GetVersion()))
		}
		b.WriteString(strings.TrimRight(string(raw), "\r\n"))
		b.WriteString("\n```\n")

		payload := []byte(b.String())
		sha, sz, upErr := uploadBlobChunks(ctx, host, payload)
		if upErr != nil {
			return &pluginv1.ExportArtifactResponse{Error: upErr}, nil
		}
		return &pluginv1.ExportArtifactResponse{
			BlobSha256:        sha,
			MimeType:          "text/markdown; charset=utf-8",
			SuggestedFilename: buildExportFilename(req.GetArtifactId(), req.GetVersion(), "md"),
			SizeBytes:         sz,
		}, nil

	default:
		return &pluginv1.ExportArtifactResponse{
			Error: &pluginv1.PluginErrorInfo{
				Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_INVALID_ARGUMENT,
				Message: fmt.Sprintf("unsupported export format %q (supported: mmd, mermaid, md, markdown)", format),
			},
		}, nil
	}
}

// ==============================
// 导出 ViewProvider 实现（ui.sdui@v1）
// ==============================

// GetView 响应 `view_id = "artifact:<artifact_id>@v<version>"`，调用 `host.Artifact()`
// 全 Unary 接口读取 `diagram.mmd` 并构建纯语义 Token 的声明式 SDUI 预览卡片。
func (p *demoDiagramPlugin) GetView(
	ctx context.Context,
	host *pluginsdk.HostClient,
	req *pluginv1.GetViewRequest,
) (*pluginv1.GetViewResponse, error) {
	en := isEnglishLocale(req.GetLocale())
	viewID := strings.TrimSpace(req.GetViewId())

	artifactID, requestedVersion, ok := parseArtifactViewID(viewID)
	if !ok {
		return &pluginv1.GetViewResponse{
			Document: buildInfoDocument(viewID, en),
		}, nil
	}

	if host == nil {
		msg := "当前未连接到产物内容服务，请稍后刷新重试。"
		if en {
			msg = "Artifact content connection is unavailable. Please refresh and try again."
		}
		return &pluginv1.GetViewResponse{
			Document: buildFallbackNoticeDocument(viewID, artifactID, requestedVersion, msg, "muted", en),
		}, nil
	}

	verResp, err := host.Artifact().GetScopedArtifactVersion(ctx, &pluginv1.GetScopedArtifactVersionRequest{
		ArtifactId: artifactID,
		Version:    requestedVersion,
	})
	if err != nil {
		msg := "暂时无法读取该版本的流程图内容，请确认插件已获读取授权。"
		if en {
			msg = "Unable to load this diagram version. Verify the plugin has read permission."
		}
		return &pluginv1.GetViewResponse{
			Document: buildFallbackNoticeDocument(viewID, artifactID, requestedVersion, msg, "amber", en),
		}, nil
	}
	if verResp.GetError() != nil {
		msg := "读取流程图版本时出现异常，请稍后重试。"
		if en {
			msg = "Failed to load this diagram version. Please retry later."
		}
		return &pluginv1.GetViewResponse{
			Document: buildFallbackNoticeDocument(viewID, artifactID, requestedVersion, msg, "destructive", en),
		}, nil
	}

	resolvedVersion := requestedVersion
	if metaVer := verResp.GetVersionMeta().GetVersion(); metaVer > 0 {
		resolvedVersion = metaVer
	}
	if resolvedVersion == 0 {
		resolvedVersion = 1
	}

	entry := findDiagramEntry(verResp.GetFiles())
	if entry == nil {
		msg := "当前版本未包含流程图入口文件 diagram.mmd，可切换「原始文件」查看完整内容。"
		if en {
			msg = "Entry file diagram.mmd is missing in this version. Switch to raw files to inspect contents."
		}
		return &pluginv1.GetViewResponse{
			Document: buildFallbackNoticeDocument(viewID, artifactID, resolvedVersion, msg, "amber", en),
		}, nil
	}

	raw, readErr := readArtifactFileBytes(ctx, host, artifactID, entry, maxPreviewBytes)
	if readErr != nil {
		msg := "读取流程图正文失败，可稍后刷新或查看原始文件。"
		if en {
			msg = "Failed to read diagram source content. Try refreshing or inspecting raw files."
		}
		return &pluginv1.GetViewResponse{
			Document: buildFallbackNoticeDocument(viewID, artifactID, resolvedVersion, msg, "destructive", en),
		}, nil
	}

	source := strings.TrimSpace(string(raw))
	return &pluginv1.GetViewResponse{
		Document: buildDiagramPreviewDocument(viewID, artifactID, resolvedVersion, source, verResp.GetVersionMeta().GetNote(), en),
	}, nil
}

// InvokeAction 处理 SDUI 卡片触发的刷新与引用动作。
func (p *demoDiagramPlugin) InvokeAction(
	ctx context.Context,
	host *pluginsdk.HostClient,
	req *pluginv1.InvokeActionRequest,
) (*pluginv1.InvokeActionResponse, error) {
	switch req.GetActionId() {
	case "refresh_diagram":
		viewResp, err := p.GetView(ctx, host, &pluginv1.GetViewRequest{
			ViewId:        req.GetViewId(),
			SessionId:     req.GetSessionId(),
			WorkspaceRoot: req.GetWorkspaceRoot(),
			Locale:        req.GetLocale(),
		})
		if err != nil {
			return &pluginv1.InvokeActionResponse{Ok: false, ErrorMessage: err.Error()}, nil
		}
		return &pluginv1.InvokeActionResponse{
			Ok:              true,
			UpdatedDocument: viewResp.GetDocument(),
		}, nil

	case "quote_diagram":
		var payload struct {
			Text string `json:"text"`
		}
		_ = json.Unmarshal([]byte(req.GetPayloadJson()), &payload)
		quote := strings.TrimSpace(payload.Text)
		if quote == "" {
			quote = "请结合当前流程图产物继续完善。"
		}
		return &pluginv1.InvokeActionResponse{
			Ok:           true,
			ComposeQuote: quote,
		}, nil

	default:
		return &pluginv1.InvokeActionResponse{
			Ok:         true,
			ResultJson: `{"handled":true}`,
		}, nil
	}
}

// ==============================
// 私有视图构建与宿主分片读写辅助
// ==============================

// parseArtifactViewID 解析标准产物视图标识 `artifact:<artifact_id>@v<version>`（或省略版本 `artifact:<artifact_id>`）。
func parseArtifactViewID(viewID string) (artifactID string, version uint64, ok bool) {
	if !strings.HasPrefix(viewID, "artifact:") {
		return "", 0, false
	}
	rest := strings.TrimPrefix(viewID, "artifact:")
	if rest == "" {
		return "", 0, false
	}
	if idx := strings.Index(rest, "@v"); idx >= 0 {
		id := strings.TrimSpace(rest[:idx])
		verStr := strings.TrimSpace(rest[idx+2:])
		if id == "" || verStr == "" {
			return "", 0, false
		}
		v, err := strconv.ParseUint(verStr, 10, 64)
		if err != nil || v == 0 {
			return "", 0, false
		}
		return id, v, true
	}
	if strings.Contains(rest, "@") {
		return "", 0, false
	}
	return strings.TrimSpace(rest), 0, strings.TrimSpace(rest) != ""
}

func readArtifactFileBytes(
	ctx context.Context,
	host *pluginsdk.HostClient,
	artifactID string,
	file *pluginv1.PluginArtifactFile,
	limit int,
) ([]byte, *pluginv1.PluginErrorInfo) {
	if file == nil {
		return nil, &pluginv1.PluginErrorInfo{
			Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
			Message: "artifact file metadata is missing",
		}
	}
	preview := file.GetInlinePreview()
	if len(preview) > 0 && (file.GetSizeBytes() == 0 || uint64(len(preview)) >= file.GetSizeBytes() || file.GetBlobSha256() == "") {
		if len(preview) > limit {
			return preview[:limit], nil
		}
		return preview, nil
	}
	if host == nil || strings.TrimSpace(file.GetBlobSha256()) == "" || strings.TrimSpace(artifactID) == "" {
		if len(preview) > 0 {
			return preview, nil
		}
		return nil, &pluginv1.PluginErrorInfo{
			Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_UNAVAILABLE,
			Message: "unable to fetch artifact file chunks without connected host client",
		}
	}

	var buf bytes.Buffer
	var offset uint64
	for {
		remaining := limit - buf.Len()
		if remaining <= 0 {
			break
		}
		chunkCap := readBlobChunkSize
		if uint32(remaining) < chunkCap {
			chunkCap = uint32(remaining)
		}
		resp, err := host.Artifact().ReadBlobChunk(ctx, &pluginv1.ReadArtifactBlobChunkRequest{
			ArtifactId: artifactID,
			BlobSha256: file.GetBlobSha256(),
			Offset:     offset,
			MaxBytes:   chunkCap,
		})
		if err != nil {
			return nil, pluginsdk.ExtractPluginError(err)
		}
		if resp.GetError() != nil {
			return nil, resp.GetError()
		}
		chunk := resp.GetChunk()
		if len(chunk) > 0 {
			buf.Write(chunk)
			offset += uint64(len(chunk))
		}
		if resp.GetEof() || len(chunk) == 0 {
			break
		}
	}
	return buf.Bytes(), nil
}

func uploadBlobChunks(
	ctx context.Context,
	host *pluginsdk.HostClient,
	payload []byte,
) (blobSHA string, sizeBytes uint64, errInfo *pluginv1.PluginErrorInfo) {
	if host == nil {
		return "", 0, &pluginv1.PluginErrorInfo{
			Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_UNAVAILABLE,
			Message: "host artifact callback unavailable for blob upload",
		}
	}
	sum := sha256.Sum256(payload)
	expectedSHA := hex.EncodeToString(sum[:])
	total := uint64(len(payload))

	var uploadID string
	var offset uint64
	for {
		end := int(offset) + maxUploadChunkSize
		if end > len(payload) {
			end = len(payload)
		}
		chunk := payload[offset:end]
		isFinal := uint64(end) >= total

		resp, err := host.Artifact().UploadBlobChunk(ctx, &pluginv1.UploadPluginArtifactBlobChunkRequest{
			UploadId:       uploadID,
			Offset:         offset,
			Chunk:          chunk,
			TotalBytes:     total,
			ExpectedSha256: expectedSHA,
			IsFinal:        isFinal,
		})
		if err != nil {
			return "", 0, pluginsdk.ExtractPluginError(err)
		}
		if resp.GetError() != nil {
			return "", 0, resp.GetError()
		}
		if uploadID == "" {
			uploadID = resp.GetUploadId()
		}
		if isFinal {
			return resp.GetBlobSha256(), resp.GetSizeBytes(), nil
		}
		offset = uint64(end)
	}
}

func buildDiagramPreviewDocument(
	viewID, artifactID string,
	version uint64,
	source, note string,
	en bool,
) *pluginv1.ViewDocument {
	stats := analyzeMermaidSource(source, en)
	issues := validateMermaidSource(source, en)
	valid := len(issues) == 0

	title := "流程图预览"
	subtitle := fmt.Sprintf("%s · 第 %d 版", stats.KindLabel, version)
	statusText := "校验通过"
	statusTone := "primary"
	nodeLabel := "节点"
	edgeLabel := "连线"
	lineLabel := "有效行数"
	sourceLabel := "Mermaid 源码"
	quoteBtnLabel := "引用到对话"
	refreshBtnLabel := "刷新预览"
	issuesHeading := "语法检查提示"
	if en {
		title = "Diagram Preview"
		subtitle = fmt.Sprintf("%s · v%d", stats.KindLabel, version)
		statusText = "Valid"
		nodeLabel = "Nodes"
		edgeLabel = "Edges"
		lineLabel = "Lines"
		sourceLabel = "Mermaid Source"
		quoteBtnLabel = "Quote to Chat"
		refreshBtnLabel = "Refresh"
		issuesHeading = "Validation Notes"
	}
	if !valid {
		statusTone = "amber"
		if en {
			statusText = fmt.Sprintf("%d issue(s)", len(issues))
		} else {
			statusText = fmt.Sprintf("需检查 %d 项", len(issues))
		}
	}
	if trimmedNote := strings.TrimSpace(note); trimmedNote != "" {
		subtitle = subtitle + " · " + truncateExcerpt(trimmedNote)
	}

	stateBytes, _ := json.Marshal(map[string]any{
		"artifactId":      artifactID,
		"version":         version,
		"diagramKind":     stats.KindKey,
		"nodeCount":       stats.NodeCount,
		"edgeCount":       stats.EdgeCount,
		"subgraphCount":   stats.SubgraphCount,
		"lineCount":       stats.LineCount,
		"valid":           valid,
		"sourceCollapsed": true,
	})

	children := []*pluginv1.ViewNode{
		{
			Id:        "header-badges",
			Kind:      "stack",
			Surface:   "base",
			PropsJson: `{"direction":"row"}`,
			Children: []*pluginv1.ViewNode{
				{Id: "badge-kind", Kind: "badge", Text: stats.KindLabel, Tone: "primary"},
				{Id: "badge-status", Kind: "badge", Text: statusText, Tone: statusTone},
				{Id: "badge-version", Kind: "badge", Text: fmt.Sprintf("v%d", version), Tone: "muted"},
			},
		},
		{
			Id:        "metrics-row",
			Kind:      "stack",
			Surface:   "base",
			PropsJson: `{"direction":"row"}`,
			Children: []*pluginv1.ViewNode{
				{Id: "stat-nodes", Kind: "stat", Label: nodeLabel, Text: strconv.Itoa(stats.NodeCount), Tone: "primary"},
				{Id: "stat-edges", Kind: "stat", Label: edgeLabel, Text: strconv.Itoa(stats.EdgeCount), Tone: "default"},
				{Id: "stat-lines", Kind: "stat", Label: lineLabel, Text: strconv.Itoa(stats.LineCount), Tone: "muted"},
			},
		},
	}

	if !valid {
		issueNodes := make([]*pluginv1.ViewNode, 0, len(issues)+1)
		issueNodes = append(issueNodes, &pluginv1.ViewNode{
			Id:   "issues-title",
			Kind: "badge",
			Text: issuesHeading,
			Tone: "amber",
		})
		for i, issue := range issues {
			issueNodes = append(issueNodes, &pluginv1.ViewNode{
				Id:   fmt.Sprintf("issue-%d", i+1),
				Kind: "text",
				Text: "• " + issue,
				Tone: "amber",
			})
		}
		children = append(children, &pluginv1.ViewNode{
			Id:        "validation-card",
			Kind:      "stack",
			Surface:   "card",
			PropsJson: `{"direction":"col"}`,
			Children:  issueNodes,
		})
	}

	previewMarkdown := fmt.Sprintf("```mermaid\n%s\n```", source)
	children = append(children,
		&pluginv1.ViewNode{
			Id:        "preview-card",
			Kind:      "stack",
			Surface:   "card",
			PropsJson: `{"direction":"col"}`,
			Children: []*pluginv1.ViewNode{
				{
					Id:      "diagram-markdown",
					Kind:    "markdown",
					Tone:    "default",
					Surface: "base",
					Text:    previewMarkdown,
				},
			},
		},
		&pluginv1.ViewNode{
			Id:       "source-collapsible",
			Kind:     "collapsible",
			Label:    sourceLabel,
			StateKey: "sourceCollapsed",
			Surface:  "card",
			Children: []*pluginv1.ViewNode{
				{
					Id:        "diagram-code",
					Kind:      "code",
					Label:     diagramEntryFile,
					Text:      source,
					PropsJson: `{"language":"mermaid"}`,
				},
			},
		},
	)

	quotePayload, _ := json.Marshal(map[string]string{
		"text": previewMarkdown,
	})

	return &pluginv1.ViewDocument{
		ViewId:    viewID,
		DataRev:   version,
		Title:     title,
		Subtitle:  subtitle,
		StateJson: string(stateBytes),
		Root: &pluginv1.ViewNode{
			Id:        "diagram-root",
			Kind:      "stack",
			Surface:   "base",
			PropsJson: `{"direction":"col"}`,
			Children:  children,
		},
		FooterActions: []*pluginv1.ViewNode{
			{
				Id:                "btn-quote-diagram",
				Kind:              "button",
				Label:             quoteBtnLabel,
				Tone:              "primary",
				ActionId:          "quote_diagram",
				ActionKind:        "compose_quote",
				ActionPayloadJson: string(quotePayload),
			},
			{
				Id:         "btn-refresh-diagram",
				Kind:       "button",
				Label:      refreshBtnLabel,
				Tone:       "default",
				ActionId:   "refresh_diagram",
				ActionKind: "call_plugin_action",
			},
		},
	}
}

func buildFallbackNoticeDocument(
	viewID, artifactID string,
	version uint64,
	message, tone string,
	en bool,
) *pluginv1.ViewDocument {
	title := "流程图预览"
	refreshLabel := "重新加载"
	if en {
		title = "Diagram Preview"
		refreshLabel = "Reload"
	}
	if version == 0 {
		version = 1
	}
	stateBytes, _ := json.Marshal(map[string]any{
		"artifactId": artifactID,
		"version":    version,
		"degraded":   true,
	})
	return &pluginv1.ViewDocument{
		ViewId:    viewID,
		DataRev:   version,
		Title:     title,
		StateJson: string(stateBytes),
		Root: &pluginv1.ViewNode{
			Id:        "fallback-root",
			Kind:      "stack",
			Surface:   "card",
			PropsJson: `{"direction":"col"}`,
			Children: []*pluginv1.ViewNode{
				{Id: "fallback-badge", Kind: "badge", Text: title, Tone: tone},
				{Id: "fallback-message", Kind: "text", Text: message, Tone: tone},
			},
		},
		FooterActions: []*pluginv1.ViewNode{
			{
				Id:         "btn-reload",
				Kind:       "button",
				Label:      refreshLabel,
				Tone:       "default",
				ActionId:   "refresh_diagram",
				ActionKind: "call_plugin_action",
			},
		},
	}
}

func buildInfoDocument(viewID string, en bool) *pluginv1.ViewDocument {
	title := "流程图产物预览"
	tip := "请在右侧「产物」面板中选中流程图产物以打开对应版本的预览视图。"
	badge := "流程图"
	if en {
		title = "Diagram Artifact Preview"
		tip = "Select a diagram artifact in the Artifacts panel to inspect its version preview."
		badge = "Diagram"
	}
	return &pluginv1.ViewDocument{
		ViewId:    viewID,
		DataRev:   1,
		Title:     title,
		StateJson: `{"ready":true}`,
		Root: &pluginv1.ViewNode{
			Id:        "info-root",
			Kind:      "stack",
			Surface:   "card",
			PropsJson: `{"direction":"col"}`,
			Children: []*pluginv1.ViewNode{
				{Id: "info-badge", Kind: "badge", Text: badge, Tone: "primary"},
				{Id: "info-empty", Kind: "empty", Text: tip, Tone: "muted"},
			},
		},
	}
}

// ==============================
// 私有 Mermaid 解析、校验与语义差异引擎
// ==============================

type diagramStats struct {
	KindKey       string // Mermaid 图表声明关键字（小写）
	KindLabel     string // 本地化图表类型展示名称
	NodeCount     int    // 去重统计的节点/参与者数量
	EdgeCount     int    // 连线/箭头语句数量
	SubgraphCount int    // subgraph 分组数量
	LineCount     int    // 剔除空白、frontmatter 与注释后的有效语句行数
}

type mermaidStmt struct {
	LineNo  uint32 // 原始源码行号（1 起始）
	Section string // 所属逻辑分区标签（header / subgraph / node / participant / diagram）
	Kind    string // 语句类别（"header" | "subgraph" | "node" | "edge" | "participant" | "stmt"）
	NodeID  string // 提取出的主节点或参与者标识（无则为空）
	Text    string // 归一化后的语句文本
}

func stripFrontmatterAndComments(source string) []struct {
	lineNo uint32
	text   string
} {
	normalized := strings.ReplaceAll(source, "\r\n", "\n")
	rawLines := strings.Split(normalized, "\n")
	out := make([]struct {
		lineNo uint32
		text   string
	}, 0, len(rawLines))

	idx := 0
	// 跳过前置空白与可选 YAML frontmatter（--- ... ---）。
	for idx < len(rawLines) && strings.TrimSpace(rawLines[idx]) == "" {
		idx++
	}
	if idx < len(rawLines) && strings.TrimSpace(rawLines[idx]) == "---" {
		endIdx := -1
		for j := idx + 1; j < len(rawLines); j++ {
			if strings.TrimSpace(rawLines[j]) == "---" {
				endIdx = j
				break
			}
		}
		if endIdx > idx {
			idx = endIdx + 1
		}
	}

	for ; idx < len(rawLines); idx++ {
		trimmed := strings.TrimSpace(rawLines[idx])
		if trimmed == "" || strings.HasPrefix(trimmed, "%%") {
			continue
		}
		out = append(out, struct {
			lineNo uint32
			text   string
		}{
			lineNo: uint32(idx + 1),
			text:   trimmed,
		})
	}
	return out
}

func validateMermaidSource(source string, en bool) []string {
	var issues []string
	lowerAll := strings.ToLower(source)
	if strings.Contains(lowerAll, "<script") {
		if en {
			issues = append(issues, "diagram.mmd must not contain <script> tags")
		} else {
			issues = append(issues, "diagram.mmd 禁止包含 <script> 标签")
		}
	}

	lines := stripFrontmatterAndComments(source)
	if len(lines) == 0 {
		if en {
			issues = append(issues, "diagram.mmd must contain a Mermaid diagram header")
		} else {
			issues = append(issues, "diagram.mmd 必须包含有效的 Mermaid 图表声明头")
		}
		return issues
	}

	headerTokens := strings.Fields(lines[0].text)
	keyword := strings.ToLower(headerTokens[0])
	if _, ok := mermaidHeaderKeywords[keyword]; !ok {
		if en {
			issues = append(issues, fmt.Sprintf("invalid Mermaid header %q on line %d (e.g. flowchart TD, graph LR, sequenceDiagram)", lines[0].text, lines[0].lineNo))
		} else {
			issues = append(issues, fmt.Sprintf("第 %d 行缺少合法的 Mermaid 声明头 %q（示例：flowchart TD、graph LR、sequenceDiagram）", lines[0].lineNo, lines[0].text))
		}
		return issues
	}

	if (keyword == "flowchart" || keyword == "graph") && len(headerTokens) >= 2 {
		dir := strings.ToUpper(strings.TrimSuffix(headerTokens[1], ";"))
		if _, ok := validFlowDirections[dir]; !ok {
			if en {
				issues = append(issues, fmt.Sprintf("unsupported flowchart direction %q (expected TD, TB, BT, RL, or LR)", headerTokens[1]))
			} else {
				issues = append(issues, fmt.Sprintf("不支持的流程图方向 %q（请使用 TD、TB、BT、RL 或 LR）", headerTokens[1]))
			}
		}
	}

	if keyword == "flowchart" || keyword == "graph" {
		subgraphOpens := 0
		endClosings := 0
		for _, ln := range lines[1:] {
			lower := strings.ToLower(ln.text)
			if strings.HasPrefix(lower, "subgraph ") || lower == "subgraph" {
				subgraphOpens++
			} else if lower == "end" {
				endClosings++
			}
		}
		if subgraphOpens > endClosings {
			if en {
				issues = append(issues, fmt.Sprintf("unclosed subgraph block (%d opened, %d closed with end)", subgraphOpens, endClosings))
			} else {
				issues = append(issues, fmt.Sprintf("存在未闭合的 subgraph 分组（打开 %d 个，闭合 %d 个）", subgraphOpens, endClosings))
			}
		}
	}

	return issues
}

func analyzeMermaidSource(source string, en bool) diagramStats {
	lines := stripFrontmatterAndComments(source)
	stats := diagramStats{
		KindKey:   "mermaid",
		KindLabel: "流程图",
		LineCount: len(lines),
	}
	if en {
		stats.KindLabel = "Diagram"
	}
	if len(lines) == 0 {
		return stats
	}

	headerTokens := strings.Fields(lines[0].text)
	keyword := strings.ToLower(headerTokens[0])
	stats.KindKey = keyword
	if en {
		if lb, ok := mermaidHeaderLabelsEN[keyword]; ok {
			stats.KindLabel = lb
		}
	} else {
		if lb, ok := mermaidHeaderKeywords[keyword]; ok {
			stats.KindLabel = lb
		}
	}

	nodes := make(map[string]struct{})
	for _, ln := range lines[1:] {
		lower := strings.ToLower(ln.text)
		if strings.HasPrefix(lower, "subgraph ") || lower == "subgraph" {
			stats.SubgraphCount++
			continue
		}
		if lower == "end" || strings.HasPrefix(lower, "classdef ") || strings.HasPrefix(lower, "style ") {
			continue
		}
		if m := participantPattern.FindStringSubmatch(ln.text); len(m) == 2 {
			nodes[m[1]] = struct{}{}
			continue
		}
		if edgePattern.MatchString(ln.text) {
			stats.EdgeCount++
			parts := edgePattern.Split(ln.text, -1)
			for _, part := range parts {
				cleaned := strings.TrimSpace(part)
				// 去除边上的 |label| 标签前缀。
				if strings.HasPrefix(cleaned, "|") {
					if endBar := strings.Index(cleaned[1:], "|"); endBar >= 0 {
						cleaned = strings.TrimSpace(cleaned[endBar+2:])
					}
				}
				if id := extractNodeID(cleaned); id != "" {
					nodes[id] = struct{}{}
				}
			}
			continue
		}
		if id := extractNodeID(ln.text); id != "" {
			nodes[id] = struct{}{}
		}
	}
	stats.NodeCount = len(nodes)
	return stats
}

func parseMermaidStatements(source string) []mermaidStmt {
	lines := stripFrontmatterAndComments(source)
	stmts := make([]mermaidStmt, 0, len(lines))
	var subgraphStack []string

	for i, ln := range lines {
		if i == 0 {
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: "header",
				Kind:    "header",
				Text:    ln.text,
			})
			continue
		}

		lower := strings.ToLower(ln.text)
		if m := subgraphPattern.FindStringSubmatch(ln.text); len(m) == 2 {
			label := strings.TrimSpace(m[1])
			subgraphStack = append(subgraphStack, label)
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: "subgraph:" + label,
				Kind:    "subgraph",
				Text:    ln.text,
			})
			continue
		}
		if lower == "end" {
			sec := "diagram"
			if len(subgraphStack) > 0 {
				sec = "subgraph:" + subgraphStack[len(subgraphStack)-1]
				subgraphStack = subgraphStack[:len(subgraphStack)-1]
			}
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: sec,
				Kind:    "subgraph",
				Text:    ln.text,
			})
			continue
		}

		section := "diagram"
		if len(subgraphStack) > 0 {
			section = "subgraph:" + subgraphStack[len(subgraphStack)-1]
		}

		if m := participantPattern.FindStringSubmatch(ln.text); len(m) == 2 {
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: "participant:" + m[1],
				Kind:    "participant",
				NodeID:  m[1],
				Text:    ln.text,
			})
			continue
		}
		if edgePattern.MatchString(ln.text) {
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: section,
				Kind:    "edge",
				NodeID:  extractNodeID(ln.text),
				Text:    ln.text,
			})
			continue
		}
		if id := extractNodeID(ln.text); id != "" {
			stmts = append(stmts, mermaidStmt{
				LineNo:  ln.lineNo,
				Section: "node:" + id,
				Kind:    "node",
				NodeID:  id,
				Text:    ln.text,
			})
			continue
		}
		stmts = append(stmts, mermaidStmt{
			LineNo:  ln.lineNo,
			Section: section,
			Kind:    "stmt",
			Text:    ln.text,
		})
	}
	return stmts
}

func diffMermaidSource(filePath, beforeSrc, afterSrc string) []*pluginv1.PluginArtifactDiffEntry {
	before := parseMermaidStatements(beforeSrc)
	after := parseMermaidStatements(afterSrc)

	m, n := len(before), len(after)
	dp := make([][]int, m+1)
	for i := range dp {
		dp[i] = make([]int, n+1)
	}
	for i := m - 1; i >= 0; i-- {
		for j := n - 1; j >= 0; j-- {
			if before[i].Text == after[j].Text {
				dp[i][j] = dp[i+1][j+1] + 1
			} else if dp[i+1][j] >= dp[i][j+1] {
				dp[i][j] = dp[i+1][j]
			} else {
				dp[i][j] = dp[i][j+1]
			}
		}
	}

	type diffOp struct {
		op   byte // '=' | '-' | '+'
		stmt mermaidStmt
	}
	var ops []diffOp
	i, j := 0, 0
	for i < m && j < n {
		if before[i].Text == after[j].Text {
			ops = append(ops, diffOp{op: '=', stmt: after[j]})
			i++
			j++
		} else if dp[i+1][j] >= dp[i][j+1] {
			ops = append(ops, diffOp{op: '-', stmt: before[i]})
			i++
		} else {
			ops = append(ops, diffOp{op: '+', stmt: after[j]})
			j++
		}
	}
	for ; i < m; i++ {
		ops = append(ops, diffOp{op: '-', stmt: before[i]})
	}
	for ; j < n; j++ {
		ops = append(ops, diffOp{op: '+', stmt: after[j]})
	}

	var entries []*pluginv1.PluginArtifactDiffEntry
	for idx := 0; idx < len(ops); {
		if ops[idx].op == '=' {
			idx++
			continue
		}
		// 聚合连续的非等长变更块，识别同节点/同声明头的原地修改（modified）。
		var removed, added []mermaidStmt
		for idx < len(ops) && ops[idx].op != '=' {
			if ops[idx].op == '-' {
				removed = append(removed, ops[idx].stmt)
			} else {
				added = append(added, ops[idx].stmt)
			}
			idx++
		}

		usedAdded := make([]bool, len(added))
		for _, r := range removed {
			matchedIdx := -1
			for ai, a := range added {
				if usedAdded[ai] {
					continue
				}
				if (r.Kind == "header" && a.Kind == "header") ||
					(r.NodeID != "" && r.NodeID == a.NodeID && r.Kind == a.Kind) {
					matchedIdx = ai
					break
				}
			}
			if matchedIdx >= 0 {
				usedAdded[matchedIdx] = true
				a := added[matchedIdx]
				entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
					Path:          filePath,
					ChangeKind:    "modified",
					SectionLabel:  a.Section,
					BlockIndex:    a.LineNo,
					BeforeExcerpt: truncateExcerpt(r.Text),
					AfterExcerpt:  truncateExcerpt(a.Text),
				})
			} else {
				entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
					Path:          filePath,
					ChangeKind:    "removed",
					SectionLabel:  r.Section,
					BlockIndex:    r.LineNo,
					BeforeExcerpt: truncateExcerpt(r.Text),
				})
			}
		}
		for ai, a := range added {
			if usedAdded[ai] {
				continue
			}
			entries = append(entries, &pluginv1.PluginArtifactDiffEntry{
				Path:         filePath,
				ChangeKind:   "added",
				SectionLabel: a.Section,
				BlockIndex:   a.LineNo,
				AfterExcerpt: truncateExcerpt(a.Text),
			})
		}
	}

	return entries
}

// ==============================
// 私有通用工具与写作规范文本
// ==============================

func extractNodeID(expr string) string {
	trimmed := strings.TrimSpace(expr)
	if trimmed == "" {
		return ""
	}
	if m := nodeDefPattern.FindStringSubmatch(trimmed); len(m) == 2 {
		return m[1]
	}
	if m := edgeNodePattern.FindStringSubmatch(trimmed); len(m) == 2 {
		lower := strings.ToLower(m[1])
		switch lower {
		case "subgraph", "end", "style", "classdef", "class", "click", "linkstyle", "direction", "note", "loop", "alt", "else", "opt", "par", "and":
			return ""
		}
		return m[1]
	}
	return ""
}

func findDiagramEntry(files []*pluginv1.PluginArtifactFile) *pluginv1.PluginArtifactFile {
	var fallback *pluginv1.PluginArtifactFile
	for _, f := range files {
		if f == nil {
			continue
		}
		fp := strings.TrimSpace(f.GetPath())
		if fp == diagramEntryFile {
			return f
		}
		if fallback == nil && strings.HasSuffix(strings.ToLower(fp), ".mmd") {
			fallback = f
		}
	}
	return fallback
}

func isSafeRelativePath(rel string) bool {
	if rel == "" || strings.HasPrefix(rel, "/") || strings.Contains(rel, `\`) || strings.ContainsRune(rel, '\x00') {
		return false
	}
	if len(rel) >= 2 && rel[1] == ':' && ((rel[0] >= 'a' && rel[0] <= 'z') || (rel[0] >= 'A' && rel[0] <= 'Z')) {
		return false
	}
	cleaned := path.Clean(rel)
	if cleaned == "." || cleaned == ".." || strings.HasPrefix(cleaned, "../") || strings.Contains(cleaned, "/../") {
		return false
	}
	if strings.HasPrefix(strings.ToLower(strings.TrimPrefix(cleaned, "./")), "_verdor") {
		return false
	}
	return true
}

func buildExportFilename(artifactID string, version uint64, ext string) string {
	base := strings.TrimSpace(artifactID)
	if base == "" {
		base = "diagram"
	}
	return fmt.Sprintf("%s-v%d.%s", base, maxVersion(version), ext)
}

func maxVersion(v uint64) uint64 {
	if v == 0 {
		return 1
	}
	return v
}

func truncateExcerpt(s string) string {
	trimmed := strings.TrimSpace(s)
	runes := []rune(trimmed)
	if len(runes) <= 160 {
		return trimmed
	}
	return string(runes[:157]) + "..."
}

func isEnglishLocale(locale string) bool {
	lower := strings.ToLower(strings.TrimSpace(locale))
	return strings.HasPrefix(lower, "en")
}

func lookupReferenceMarkdown(name string, en bool) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(name)) {
	case "flowchart":
		if en {
			return refFlowchartEN, true
		}
		return refFlowchartZH, true
	case "sequence":
		if en {
			return refSequenceEN, true
		}
		return refSequenceZH, true
	default:
		return "", false
	}
}

const guidanceMarkdownZH = `# 流程图产物写作规范（Mermaid）

- 入口文件固定为 ` + "`diagram.mmd`" + `（UTF-8 纯文本），首条有效语句必须为合法的 Mermaid 图表声明头（如 ` + "`flowchart TD`" + `、` + "`graph LR`" + `、` + "`sequenceDiagram`" + `、` + "`stateDiagram-v2`" + `、` + "`classDiagram`" + `、` + "`erDiagram`" + `）。
- 含括号、冒号、引号或中文标点的节点标签应使用双引号包裹，例如 ` + "`gateway[\"请求网关 (HTTPS)\"]`" + `。
- 每个 ` + "`subgraph`" + ` 分组必须对应闭合的 ` + "`end`" + `；禁止在内容中嵌入 ` + "`<script>`" + ` 标签。
- 需要详细写法时，可按需读取参考页：` + "`flowchart`" + `（流程图与架构图）、` + "`sequence`" + `（时序图与状态图）。`

const guidanceMarkdownEN = `# Diagram Artifact Authoring Guide (Mermaid)

- Store the diagram source in ` + "`diagram.mmd`" + ` (UTF-8 plain text) starting with a valid Mermaid header (e.g. ` + "`flowchart TD`" + `, ` + "`graph LR`" + `, ` + "`sequenceDiagram`" + `, ` + "`stateDiagram-v2`" + `, ` + "`classDiagram`" + `, ` + "`erDiagram`" + `).
- Wrap node labels containing parentheses, colons, or punctuation in double quotes, e.g. ` + "`gateway[\"API Gateway (HTTPS)\"]`" + `.
- Close every ` + "`subgraph`" + ` block with a matching ` + "`end`" + ` and never embed ` + "`<script>`" + ` tags.
- Request reference pages on demand when needed: ` + "`flowchart`" + ` or ` + "`sequence`" + `.`

const refFlowchartZH = `# 流程图与架构图语法参考

` + "```mermaid" + `
flowchart LR
  subgraph Client["客户端"]
    A["工作台"]
  end
  subgraph Core["执行核心"]
    B["产物服务"]
    C{"校验"}
  end
  A -->|"创建"| B
  B --> C
` + "```" + `

- 方向仅限 ` + "`TD`" + `、` + "`TB`" + `、` + "`BT`" + `、` + "`RL`" + `、` + "`LR`" + `。
- 推荐为节点使用语义化简短 ID，并将完整中文名称放在双引号标签内。`

const refFlowchartEN = `# Flowchart & Architecture Reference

` + "```mermaid" + `
flowchart LR
  subgraph Client["Client"]
    A["Workbench"]
  end
  subgraph Core["Core Engine"]
    B["Artifact Service"]
    C{"Validate"}
  end
  A -->|"Create"| B
  B --> C
` + "```" + `

- Use directions ` + "`TD`" + `, ` + "`TB`" + `, ` + "`BT`" + `, ` + "`RL`" + `, or ` + "`LR`" + `.
- Keep node IDs short and quote labels with punctuation.`

const refSequenceZH = `# 时序图与状态图语法参考

` + "```mermaid" + `
sequenceDiagram
  participant User as 用户
  participant App as 工作台
  participant Plugin as 流程图插件

  User->>App: 查看流程图
  App->>Plugin: 请求预览视图
  Plugin-->>App: 返回声明式预览卡片
` + "```" + `

- 推荐显式声明 ` + "`participant`" + ` 别名以提升多角色交互可读性。
- 状态机图表推荐使用 ` + "`stateDiagram-v2`" + ` 声明头。`

const refSequenceEN = `# Sequence & State Diagram Reference

` + "```mermaid" + `
sequenceDiagram
  participant User
  participant App as Workbench
  participant Plugin as Diagram Plugin

  User->>App: Open diagram artifact
  App->>Plugin: GetView(artifact:<id>@v<ver>)
  Plugin-->>App: Declarative SDUI preview
` + "```" + `

- Declare explicit ` + "`participant`" + ` aliases for multi-actor flows.
- Prefer ` + "`stateDiagram-v2`" + ` for state machines.`

// ==============================
// 进程入口
// ==============================

func main() {
	impl := newDemoDiagramPlugin()
	if err := pluginsdk.Serve(pluginsdk.ServeConfig{
		PluginID: diagramPluginID,
		Version:  diagramPluginVersion,
		ProvidedAbilities: []string{
			pluginsdk.AbilityArtifactType,
			pluginsdk.AbilityUISDUI,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostArtifact,
		},
		ArtifactTypes: impl,
		Views:         impl,
	}); err != nil {
		os.Exit(1)
	}
}
