package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
	"google.golang.org/grpc"
)

// ==============================
// 私有宿主回调内存桩（模拟 host.artifact@v1 全 Unary 回调）
// ==============================

type fakeHostCallbackClient struct {
	pluginv1.HostCallbackServiceClient

	versions map[string]*pluginv1.GetScopedArtifactVersionResponse
	blobs    map[string][]byte
	uploads  map[string][]byte

	readChunkCalls   int
	uploadChunkCalls int
}

func newFakeHostCallbackClient() *fakeHostCallbackClient {
	return &fakeHostCallbackClient{
		versions: make(map[string]*pluginv1.GetScopedArtifactVersionResponse),
		blobs:    make(map[string][]byte),
		uploads:  make(map[string][]byte),
	}
}

func (f *fakeHostCallbackClient) GetScopedArtifactVersion(
	_ context.Context,
	in *pluginv1.GetScopedArtifactVersionRequest,
	_ ...grpc.CallOption,
) (*pluginv1.GetScopedArtifactVersionResponse, error) {
	key := in.GetArtifactId()
	if resp, ok := f.versions[key]; ok {
		return resp, nil
	}
	return &pluginv1.GetScopedArtifactVersionResponse{
		Error: &pluginv1.PluginErrorInfo{
			Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
			Message: "artifact version not found",
		},
	}, nil
}

func (f *fakeHostCallbackClient) ReadArtifactBlobChunk(
	_ context.Context,
	in *pluginv1.ReadArtifactBlobChunkRequest,
	_ ...grpc.CallOption,
) (*pluginv1.ReadArtifactBlobChunkResponse, error) {
	f.readChunkCalls++
	data, ok := f.blobs[in.GetBlobSha256()]
	if !ok {
		return &pluginv1.ReadArtifactBlobChunkResponse{
			Error: &pluginv1.PluginErrorInfo{
				Code:    pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND,
				Message: "blob not found",
			},
		}, nil
	}
	offset := int(in.GetOffset())
	if offset >= len(data) {
		return &pluginv1.ReadArtifactBlobChunkResponse{
			BlobSha256: in.GetBlobSha256(),
			Offset:     in.GetOffset(),
			TotalBytes: uint64(len(data)),
			Eof:        true,
		}, nil
	}
	maxBytes := int(in.GetMaxBytes())
	if maxBytes <= 0 || maxBytes > 24 {
		// 故意以小分片返回，确保多轮 ReadBlobChunk 分页拼接逻辑被测试覆盖。
		maxBytes = 24
	}
	end := offset + maxBytes
	if end > len(data) {
		end = len(data)
	}
	return &pluginv1.ReadArtifactBlobChunkResponse{
		BlobSha256: in.GetBlobSha256(),
		Offset:     in.GetOffset(),
		TotalBytes: uint64(len(data)),
		Chunk:      append([]byte(nil), data[offset:end]...),
		Eof:        end >= len(data),
	}, nil
}

func (f *fakeHostCallbackClient) UploadPluginArtifactBlobChunk(
	_ context.Context,
	in *pluginv1.UploadPluginArtifactBlobChunkRequest,
	_ ...grpc.CallOption,
) (*pluginv1.UploadPluginArtifactBlobChunkResponse, error) {
	f.uploadChunkCalls++
	uid := in.GetUploadId()
	if uid == "" {
		uid = "upl-demo-1"
	}
	f.uploads[uid] = append(f.uploads[uid], in.GetChunk()...)
	buf := f.uploads[uid]
	if !in.GetIsFinal() {
		return &pluginv1.UploadPluginArtifactBlobChunkResponse{
			UploadId:      uid,
			ReceivedBytes: uint64(len(buf)),
			Finalized:     false,
		}, nil
	}
	sum := sha256.Sum256(buf)
	sha := hex.EncodeToString(sum[:])
	f.blobs[sha] = append([]byte(nil), buf...)
	return &pluginv1.UploadPluginArtifactBlobChunkResponse{
		UploadId:      uid,
		ReceivedBytes: uint64(len(buf)),
		Finalized:     true,
		BlobSha256:    sha,
		SizeBytes:     uint64(len(buf)),
	}, nil
}

// ==============================
// ArtifactTypeProvider 单测
// ==============================

func TestGetArtifactTypeGuidanceProgressiveDisclosure(t *testing.T) {
	p := newDemoDiagramPlugin()
	ctx := context.Background()

	// 1. 默认仅返回核心写作规范，不附带参考页正文。
	base, err := p.GetArtifactTypeGuidance(ctx, nil, &pluginv1.GetArtifactTypeGuidanceRequest{
		TypeName: "diagram",
		Locale:   "zh-CN",
	})
	if err != nil {
		t.Fatalf("GetArtifactTypeGuidance returned error: %v", err)
	}
	if base.GetError() != nil || base.GetFormatVersion() != 1 || !strings.Contains(base.GetGuidanceMarkdown(), "diagram.mmd") {
		t.Fatalf("unexpected base guidance: %+v", base)
	}
	if base.GetReferenceMarkdown() != "" {
		t.Fatalf("expected empty reference markdown when reference_name omitted, got %q", base.GetReferenceMarkdown())
	}

	// 2. 按需请求 flowchart 参考页（含英文 locale）。
	refResp, err := p.GetArtifactTypeGuidance(ctx, nil, &pluginv1.GetArtifactTypeGuidanceRequest{
		TypeName:      "diagram",
		ReferenceName: "flowchart",
		Locale:        "en-US",
	})
	if err != nil || refResp.GetError() != nil {
		t.Fatalf("reference guidance failed: resp=%+v err=%v", refResp, err)
	}
	if refResp.GetReferenceName() != "flowchart" || !strings.Contains(refResp.GetReferenceMarkdown(), "flowchart LR") {
		t.Fatalf("expected flowchart reference content, got %+v", refResp)
	}

	// 3. 未知参考页返回 NOT_FOUND。
	unknownRef, err := p.GetArtifactTypeGuidance(ctx, nil, &pluginv1.GetArtifactTypeGuidanceRequest{
		TypeName:      "diagram",
		ReferenceName: "nonexistent",
	})
	if err != nil || unknownRef.GetError().GetCode() != pluginv1.PluginErrorCode_PLUGIN_ERROR_CODE_NOT_FOUND {
		t.Fatalf("expected NOT_FOUND for unknown reference, got resp=%+v err=%v", unknownRef, err)
	}
}

func TestValidateArtifactMermaidRules(t *testing.T) {
	p := newDemoDiagramPlugin()
	ctx := context.Background()

	// 1. 合法流程图（含 YAML frontmatter 与注释）通过校验。
	validSrc := "---\ntitle: Demo\n---\n%% comment\nflowchart TD\n  A[\"开始\"] --> B[\"结束\"]\n"
	okResp, err := p.ValidateArtifact(ctx, nil, &pluginv1.ValidateArtifactRequest{
		TypeName:      "diagram",
		FormatVersion: 1,
		Files: []*pluginv1.PluginArtifactFile{
			{Path: "diagram.mmd", InlinePreview: []byte(validSrc), SizeBytes: uint64(len(validSrc))},
		},
	})
	if err != nil || !okResp.GetValid() || len(okResp.GetIssues()) != 0 {
		t.Fatalf("expected valid mermaid diagram, got resp=%+v err=%v", okResp, err)
	}

	// 2. 缺失 diagram.mmd 拒绝。
	missingResp, err := p.ValidateArtifact(ctx, nil, &pluginv1.ValidateArtifactRequest{
		TypeName:      "diagram",
		FormatVersion: 1,
		Files:         []*pluginv1.PluginArtifactFile{{Path: "notes.txt", InlinePreview: []byte("hello"), SizeBytes: 5}},
	})
	if err != nil || missingResp.GetValid() || len(missingResp.GetIssues()) == 0 {
		t.Fatalf("expected missing diagram.mmd to fail validation, got resp=%+v err=%v", missingResp, err)
	}

	// 3. 非法 Mermaid 声明头拒绝。
	badHeader := "notAMermaidChart\n  A --> B\n"
	badHeaderResp, err := p.ValidateArtifact(ctx, nil, &pluginv1.ValidateArtifactRequest{
		TypeName:      "diagram",
		FormatVersion: 1,
		Files:         []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(badHeader), SizeBytes: uint64(len(badHeader))}},
	})
	if err != nil || badHeaderResp.GetValid() || len(badHeaderResp.GetIssues()) == 0 {
		t.Fatalf("expected invalid header to fail validation, got resp=%+v err=%v", badHeaderResp, err)
	}

	// 4. 未闭合 subgraph 与 <script> 注入拒绝。
	unclosed := "flowchart LR\n  subgraph Core\n    A[\"<script>alert(1)</script>\"] --> B\n"
	unclosedResp, err := p.ValidateArtifact(ctx, nil, &pluginv1.ValidateArtifactRequest{
		TypeName:      "diagram",
		FormatVersion: 1,
		Files:         []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(unclosed), SizeBytes: uint64(len(unclosed))}},
	})
	if err != nil || unclosedResp.GetValid() || len(unclosedResp.GetIssues()) < 2 {
		t.Fatalf("expected both script tag and unclosed subgraph issues, got resp=%+v err=%v", unclosedResp, err)
	}
}

func TestDiffArtifactLineAndNodeSemantics(t *testing.T) {
	p := newDemoDiagramPlugin()
	ctx := context.Background()

	v1 := "flowchart TD\n  A[\"旧网关\"]\n  B[\"存储\"]\n  A --> B\n"
	v2 := "flowchart LR\n  A[\"新网关\"]\n  B[\"存储\"]\n  C[\"审计\"]\n  A --> B\n  B --> C\n"

	resp, err := p.DiffArtifact(ctx, nil, &pluginv1.DiffArtifactRequest{
		TypeName:          "diagram",
		FromFormatVersion: 1,
		ToFormatVersion:   1,
		FromFiles:         []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(v1)}},
		ToFiles:           []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(v2)}},
	})
	if err != nil {
		t.Fatalf("DiffArtifact failed: %v", err)
	}

	var sawHeaderMod, sawNodeAMod, sawNodeCAdded, sawEdgeAdded bool
	for _, e := range resp.GetEntries() {
		switch {
		case e.GetChangeKind() == "modified" && e.GetSectionLabel() == "header":
			sawHeaderMod = true
		case e.GetChangeKind() == "modified" && e.GetSectionLabel() == "node:A":
			sawNodeAMod = true
		case e.GetChangeKind() == "added" && e.GetSectionLabel() == "node:C":
			sawNodeCAdded = true
		case e.GetChangeKind() == "added" && strings.Contains(e.GetAfterExcerpt(), "B --> C"):
			sawEdgeAdded = true
		}
	}
	if !sawHeaderMod || !sawNodeAMod || !sawNodeCAdded || !sawEdgeAdded {
		t.Fatalf("expected header mod, node:A mod, node:C added, and edge added; got %+v", resp.GetEntries())
	}

	// 相同版本返回空差异。
	sameResp, err := p.DiffArtifact(ctx, nil, &pluginv1.DiffArtifactRequest{
		TypeName:  "diagram",
		FromFiles: []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(v2)}},
		ToFiles:   []*pluginv1.PluginArtifactFile{{Path: "diagram.mmd", InlinePreview: []byte(v2)}},
	})
	if err != nil || len(sameResp.GetEntries()) != 0 {
		t.Fatalf("expected zero diff entries for identical diagram, got %+v err=%v", sameResp, err)
	}
}

func TestMigrateAndExportArtifact(t *testing.T) {
	p := newDemoDiagramPlugin()
	ctx := context.Background()

	// 1. 历史 v0 -> v1 迁移：规范化 CRLF 并将 legacy index.mmd 归一为 diagram.mmd。
	migOK, err := p.MigrateArtifact(ctx, nil, &pluginv1.MigrateArtifactRequest{
		TypeName:          "diagram",
		FromFormatVersion: 0,
		ToFormatVersion:   1,
		Files: []*pluginv1.PluginArtifactFile{
			{Path: "index.mmd", InlinePreview: []byte("graph TD\r\n  A --> B\r\n")},
		},
	})
	if err != nil || !migOK.GetMigrated() || migOK.GetNewFormatVersion() != 1 || len(migOK.GetFiles()) != 1 {
		t.Fatalf("expected v0->v1 migration to succeed, got %+v err=%v", migOK, err)
	}
	if migOK.GetFiles()[0].GetPath() != "diagram.mmd" || strings.Contains(string(migOK.GetFiles()[0].GetInlineContent()), "\r") {
		t.Fatalf("expected normalized diagram.mmd without CRLF, got %+v", migOK.GetFiles()[0])
	}

	// 2. 不支持的目标版本安全保留旧版。
	migFail, err := p.MigrateArtifact(ctx, nil, &pluginv1.MigrateArtifactRequest{
		TypeName:          "diagram",
		FromFormatVersion: 1,
		ToFormatVersion:   2,
	})
	if err != nil || migFail.GetMigrated() || migFail.GetNewFormatVersion() != 1 || migFail.GetFailureReason() == "" {
		t.Fatalf("expected unsupported v1->v2 migration to preserve v1, got %+v err=%v", migFail, err)
	}

	// 3. 导出原生 .mmd 直接复用已有 CAS blob_sha256（最小只读权限即可完成）。
	src := "flowchart TD\n  A[\"起点\"] --> B[\"终点\"]\n"
	sum := sha256.Sum256([]byte(src))
	sha := hex.EncodeToString(sum[:])

	mmdExp, err := p.ExportArtifact(ctx, nil, &pluginv1.ExportArtifactRequest{
		ArtifactId:    "art_01DEMO",
		Version:       2,
		TypeName:      "diagram",
		FormatVersion: 1,
		ExportFormat:  "mmd",
		Files: []*pluginv1.PluginArtifactFile{
			{Path: "diagram.mmd", BlobSha256: sha, SizeBytes: uint64(len(src)), InlinePreview: []byte(src)},
		},
	})
	if err != nil || mmdExp.GetError() != nil || mmdExp.GetBlobSha256() != sha || mmdExp.GetMimeType() != "text/vnd.mermaid" {
		t.Fatalf("expected direct mmd export reusing blob_sha256, got %+v err=%v", mmdExp, err)
	}

	// 4. 导出 markdown 经全 Unary UploadBlobChunk 落盘并返回新 blob_sha256。
	fake := newFakeHostCallbackClient()
	fake.blobs[sha] = []byte(src)
	host := pluginsdk.NewHostClient(fake, "tok")

	mdExp, err := p.ExportArtifact(ctx, host, &pluginv1.ExportArtifactRequest{
		ArtifactId:    "art_01DEMO",
		Version:       2,
		TypeName:      "diagram",
		FormatVersion: 1,
		ExportFormat:  "markdown",
		Files: []*pluginv1.PluginArtifactFile{
			{Path: "diagram.mmd", BlobSha256: sha, SizeBytes: uint64(len(src))},
		},
	})
	if err != nil || mdExp.GetError() != nil || mdExp.GetBlobSha256() == "" || mdExp.GetMimeType() != "text/markdown; charset=utf-8" {
		t.Fatalf("expected markdown export via UploadBlobChunk, got %+v err=%v", mdExp, err)
	}
	if fake.readChunkCalls < 2 || fake.uploadChunkCalls != 1 {
		t.Fatalf("expected paged ReadBlobChunk (>=2) and UploadBlobChunk (=1), got read=%d upload=%d", fake.readChunkCalls, fake.uploadChunkCalls)
	}
	exportedBody := string(fake.blobs[mdExp.GetBlobSha256()])
	if !strings.Contains(exportedBody, "```mermaid\n"+strings.TrimSpace(src)) {
		t.Fatalf("unexpected exported markdown body: %q", exportedBody)
	}
}

// ==============================
// ViewProvider（SDUI 预览卡片与语义 Token 合规）单测
// ==============================

func TestViewProviderArtifactPreviewAndSemanticTokens(t *testing.T) {
	p := newDemoDiagramPlugin()
	srv := pluginsdk.NewServer(pluginsdk.ServeConfig{
		PluginID:      diagramPluginID,
		Version:       diagramPluginVersion,
		ArtifactTypes: p,
		Views:         p,
	})

	src := "sequenceDiagram\n  participant U as 用户\n  participant D as 守护进程\n  U->>D: 读取产物版本\n  D-->>U: 返回内容分片\n"
	sum := sha256.Sum256([]byte(src))
	sha := hex.EncodeToString(sum[:])

	fake := newFakeHostCallbackClient()
	fake.blobs[sha] = []byte(src)
	fake.versions["art_01DIAGRAM"] = &pluginv1.GetScopedArtifactVersionResponse{
		VersionMeta: &pluginv1.PluginArtifactVersionMeta{
			ArtifactId:    "art_01DIAGRAM",
			Version:       3,
			TypeName:      "diagram",
			FormatVersion: 1,
			Note:          "补充时序交互",
			FileCount:     1,
			TotalBytes:    uint64(len(src)),
		},
		Files: []*pluginv1.PluginArtifactFile{
			// 刻意省略 InlinePreview，强制验证 GetView 经由 ReadBlobChunk 多片读取。
			{Path: "diagram.mmd", BlobSha256: sha, SizeBytes: uint64(len(src)), MimeType: "text/vnd.mermaid"},
		},
	}

	host := pluginsdk.NewHostClient(fake, "tok")
	ctx := pluginsdk.WithCallHostClient(context.Background(), host)

	resp, err := srv.GetView(ctx, &pluginv1.GetViewRequest{
		ViewId: "artifact:art_01DIAGRAM@v3",
		Slot:   "sheet",
		Locale: "zh-CN",
	})
	if err != nil {
		t.Fatalf("GetView failed: %v", err)
	}
	doc := resp.GetDocument()
	if doc == nil || doc.GetLayoutHash() == "" || doc.GetDataRev() != 3 {
		t.Fatalf("expected SDUI ViewDocument with computed layout_hash and data_rev=3, got %+v", doc)
	}
	if fake.readChunkCalls < 2 {
		t.Fatalf("expected GetView to page ReadBlobChunk multiple times, got %d call(s)", fake.readChunkCalls)
	}
	if !strings.Contains(doc.GetSubtitle(), "时序图") || !strings.Contains(doc.GetSubtitle(), "第 3 版") {
		t.Fatalf("unexpected subtitle %q", doc.GetSubtitle())
	}

	// 验证全部 SDUI 节点仅使用合法语义 Token 且零硬编码色值。
	assertSemanticTokensOnly(t, doc.GetRoot())
	for _, act := range doc.GetFooterActions() {
		assertSemanticTokensOnly(t, act)
	}

	// 验证二次请求携带相同 layout_hash + data_rev 命中缓存协商 NotModified。
	cached, err := srv.GetView(ctx, &pluginv1.GetViewRequest{
		ViewId:          "artifact:art_01DIAGRAM@v3",
		Slot:            "sheet",
		Locale:          "zh-CN",
		KnownLayoutHash: doc.GetLayoutHash(),
		KnownDataRev:    doc.GetDataRev(),
	})
	if err != nil || !cached.GetNotModified() {
		t.Fatalf("expected NotModified=true on cached GetView, got %+v err=%v", cached, err)
	}

	// 验证 refresh_diagram 动作返回刷新后的文档。
	actResp, err := srv.InvokeAction(ctx, &pluginv1.InvokeActionRequest{
		ViewId:   "artifact:art_01DIAGRAM@v3",
		ActionId: "refresh_diagram",
		Locale:   "zh-CN",
	})
	if err != nil || !actResp.GetOk() || actResp.GetUpdatedDocument() == nil {
		t.Fatalf("expected refresh_diagram action to return updated document, got %+v err=%v", actResp, err)
	}
}

func TestManifestAndReferencesExistOnDisk(t *testing.T) {
	pluginRoot := filepath.Join("..", "..")
	raw, err := os.ReadFile(filepath.Join(pluginRoot, "manifest.json"))
	if err != nil {
		t.Fatalf("read manifest.json: %v", err)
	}
	var m struct {
		ID            string   `json:"id"`
		Permissions   []string `json:"permissions"`
		ArtifactTypes []struct {
			TypeName   string `json:"typeName"`
			EntryFile  string `json:"entryFile"`
			References []struct {
				Name string `json:"name"`
				Path string `json:"path"`
			} `json:"references"`
		} `json:"artifactTypes"`
	}
	if err := json.Unmarshal(raw, &m); err != nil {
		t.Fatalf("parse manifest.json: %v", err)
	}
	if m.ID != diagramPluginID || len(m.ArtifactTypes) != 1 || m.ArtifactTypes[0].TypeName != diagramTypeName {
		t.Fatalf("unexpected manifest content: %+v", m)
	}
	permSet := make(map[string]bool, len(m.Permissions))
	for _, perm := range m.Permissions {
		permSet[perm] = true
	}
	if !permSet["artifact:read"] || !permSet["artifact:write"] {
		t.Fatalf("manifest.json permissions must include artifact:read and artifact:write (for ExportArtifact UploadBlobChunk), got %v", m.Permissions)
	}
	for _, ref := range m.ArtifactTypes[0].References {
		if _, err := os.Stat(filepath.Join(pluginRoot, ref.Path)); err != nil {
			t.Fatalf("manifest reference %q missing file %q: %v", ref.Name, ref.Path, err)
		}
	}
}

var hardcodedColorRe = regexp.MustCompile(`(?i)(#[0-9a-f]{3,8}\b|\brgba?\s*\(|\bhsla?\s*\()`)

func assertSemanticTokensOnly(t *testing.T, node *pluginv1.ViewNode) {
	t.Helper()
	if node == nil {
		return
	}
	allowedTones := map[string]bool{"": true, "default": true, "primary": true, "muted": true, "destructive": true, "amber": true}
	allowedSurfaces := map[string]bool{"": true, "base": true, "card": true, "elevated": true}
	if !allowedTones[node.GetTone()] {
		t.Fatalf("node %q uses non-semantic tone %q", node.GetId(), node.GetTone())
	}
	if !allowedSurfaces[node.GetSurface()] {
		t.Fatalf("node %q uses non-semantic surface %q", node.GetId(), node.GetSurface())
	}
	for _, field := range []string{node.GetTone(), node.GetSurface(), node.GetPropsJson()} {
		if hardcodedColorRe.MatchString(field) {
			t.Fatalf("node %q contains hardcoded color token in %q", node.GetId(), field)
		}
	}
	for _, ch := range node.GetChildren() {
		assertSemanticTokensOnly(t, ch)
	}
}
