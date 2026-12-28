package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"regexp"
	"strings"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
)

// ==============================
// 私有正则校验与插件实例
// ==============================

var (
	ghLinkRe = regexp.MustCompile(`^https://github\.com/([^/]+)/([^/]+)/(issues|pull)/([0-9]+)$`)
	ghSlugRe = regexp.MustCompile(`^[A-Za-z0-9_.-]{1,100}$`)
)

// validateGitHubSlug 校验 GitHub owner / repo 标识符，阻断路径穿越与非法字符注入。
func validateGitHubSlug(s string) bool {
	if s == "." || s == ".." {
		return false
	}
	return ghSlugRe.MatchString(s)
}

// githubBridge 实现 GitHub 协同插件的完整 Provider 契约（依据 spec/0005 与 design/0014，含 host.git@v1、events:workspace 与 git.commit_message@v1）。
type githubBridge struct{}

// ==============================
// 导出能力接口实现（ToolProvider / ViewProvider / LinkCard / Board / Events / CommitMessage）
// ==============================

// Tools 返回本插件暴露的 AI 工具定义清单（get_pull_request、需人工审批的 comment_issue 与 inspect_local_git）。
func (g *githubBridge) Tools() []*pluginv1.ToolDefinition {
	return []*pluginv1.ToolDefinition{
		{
			Name:             "get_pull_request",
			Description:      "获取指定 GitHub 仓库 Pull Request 的标题、状态与检查结果",
			RequiresApproval: false,
			InputSchemaJson:  `{"type":"object","properties":{"owner":{"type":"string"},"repo":{"type":"string"},"number":{"type":"integer"}},"required":["owner","repo","number"]}`,
		},
		{
			Name:             "comment_issue",
			Description:      "向指定 GitHub Issue 或 Pull Request 发表评论（须人工审批）",
			RequiresApproval: true,
			InputSchemaJson:  `{"type":"object","properties":{"owner":{"type":"string"},"repo":{"type":"string"},"number":{"type":"integer"},"body":{"type":"string"}},"required":["owner","repo","number","body"]}`,
		},
		{
			Name:             "inspect_local_git",
			Description:      "经 host.git@v1 读取当前授权仓库的 Git 状态、未推送提交、单文件 Diff 与 Worktree 拓扑",
			RequiresApproval: false,
			InputSchemaJson:  `{"type":"object","properties":{"mountId":{"type":"string"},"filePath":{"type":"string"}}}`,
		},
	}
}

// CallTool 分发执行 GitHub PR 查询、Issue/PR 评论（经 host.http@v1 与 secret:github_token 代理）
// 及本地 Git 状态与 Worktree 巡检（经 host.git@v1 代理）。
func (g *githubBridge) CallTool(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.CallToolRequest) (*pluginv1.CallToolResponse, error) {
	switch req.GetToolName() {
	case "get_pull_request":
		var in struct {
			Owner  string `json:"owner"`
			Repo   string `json:"repo"`
			Number int    `json:"number"`
		}
		if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil || !validateGitHubSlug(in.Owner) || !validateGitHubSlug(in.Repo) || in.Number <= 0 {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "invalid owner/repo/number"}, nil
		}
		if host == nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "host callback unavailable"}, nil
		}
		headers := map[string]string{
			"Accept":     "application/vnd.github+json",
			"User-Agent": "VerdorPlugins-GitHubBridge/0.1.0",
		}
		if token, found, err := host.GetSecret(ctx, "github_token"); err == nil && found && strings.TrimSpace(token) != "" {
			headers["Authorization"] = "Bearer " + strings.TrimSpace(token)
		}
		resp, err := host.HttpFetch(ctx, &pluginv1.HttpFetchRequest{
			Method:  "GET",
			Url:     fmt.Sprintf("https://api.github.com/repos/%s/%s/pulls/%d", url.PathEscape(in.Owner), url.PathEscape(in.Repo), in.Number),
			Headers: headers,
		})
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: err.Error()}, nil
		}
		if resp.GetErrorMessage() != "" {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: resp.GetErrorMessage()}, nil
		}
		return &pluginv1.CallToolResponse{Ok: resp.GetStatusCode() < 400, OutputJson: string(resp.GetBody())}, nil

	case "comment_issue":
		var in struct {
			Owner  string `json:"owner"`
			Repo   string `json:"repo"`
			Number int    `json:"number"`
			Body   string `json:"body"`
		}
		if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil || !validateGitHubSlug(in.Owner) || !validateGitHubSlug(in.Repo) || in.Number <= 0 || strings.TrimSpace(in.Body) == "" {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "invalid comment arguments"}, nil
		}
		if host == nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "host callback unavailable"}, nil
		}
		token, found, err := host.GetSecret(ctx, "github_token")
		if err != nil || !found || strings.TrimSpace(token) == "" {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "secret:github_token is not configured"}, nil
		}
		headers := map[string]string{
			"Accept":        "application/vnd.github+json",
			"Authorization": "Bearer " + strings.TrimSpace(token),
			"Content-Type":  "application/json",
			"User-Agent":    "VerdorPlugins-GitHubBridge/0.1.0",
		}
		bodyJSON, _ := json.Marshal(map[string]string{"body": in.Body})
		resp, err := host.HttpFetch(ctx, &pluginv1.HttpFetchRequest{
			Method:  "POST",
			Url:     fmt.Sprintf("https://api.github.com/repos/%s/%s/issues/%d/comments", url.PathEscape(in.Owner), url.PathEscape(in.Repo), in.Number),
			Headers: headers,
			Body:    bodyJSON,
		})
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: err.Error()}, nil
		}
		return &pluginv1.CallToolResponse{Ok: resp.GetStatusCode() < 400, OutputJson: string(resp.GetBody()), ErrorMessage: resp.GetErrorMessage()}, nil

	case "inspect_local_git":
		if host == nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "host callback unavailable"}, nil
		}
		var in struct {
			MountID  string `json:"mountId"`
			FilePath string `json:"filePath"`
		}
		_ = json.Unmarshal([]byte(req.GetInputJson()), &in)

		sumResp, err := host.Git().GetSummary(ctx, &pluginv1.GetGitSummaryRequest{MountId: in.MountID})
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: pluginsdk.ExtractPluginError(err).GetMessage()}, nil
		}
		wtResp, _ := host.Git().ListWorktrees(ctx, &pluginv1.ListWorktreeTopologyRequest{MountId: in.MountID})
		result := map[string]any{
			"branch":           sumResp.GetSummary().GetBranch(),
			"head_sha":         sumResp.GetSummary().GetHeadSha(),
			"clean":            sumResp.GetSummary().GetClean(),
			"unpushed_commits": len(sumResp.GetSummary().GetUnpushedCommits()),
			"changed_files":    len(sumResp.GetSummary().GetChangedFiles()),
			"worktrees":        len(wtResp.GetWorktrees()),
		}
		if fp := strings.TrimSpace(in.FilePath); fp != "" {
			if diffResp, dErr := host.Git().GetFileDiff(ctx, &pluginv1.GetWorkspaceFileDiffRequest{
				MountId:      in.MountID,
				RelativePath: fp,
				MaxBytes:     16 * 1024,
			}); dErr == nil && diffResp != nil {
				result["diff_additions"] = diffResp.GetAdditions()
				result["diff_deletions"] = diffResp.GetDeletions()
				result["diff_truncated"] = diffResp.GetTruncated()
			}
		}
		raw, _ := json.Marshal(result)
		return &pluginv1.CallToolResponse{Ok: true, OutputJson: string(raw)}, nil

	default:
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "unknown tool: " + req.GetToolName()}, nil
	}
}

// GetView 返回采用纯语义 Token 构建的 GitHub 协同桥声明式 SDUI 视图文档（ui.sdui@v1）。
func (g *githubBridge) GetView(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   1,
			Title:     "GitHub 协同桥",
			Subtitle:  "经宿主代理访问 api.github.com，并已接入受控 Git 摘要与提交草稿",
			StateJson: `{"configured":true}`,
			Root: &pluginv1.ViewNode{
				Id:      "gh-root",
				Kind:    "stack",
				Surface: "base",
				Children: []*pluginv1.ViewNode{
					{Id: "gh-badge", Kind: "badge", Text: "network:api.github.com", Tone: "primary"},
					{Id: "gh-tip", Kind: "text", Text: "贴入 GitHub PR/Issue 链接即可自动触发 LinkCard 解析，或在 Git 提交框生成提交说明草稿。", Tone: "muted"},
				},
			},
		},
	}, nil
}

// InvokeAction 处理 SDUI 视图触发的交互动作并返回确认结果。
func (g *githubBridge) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"status":"ok"}`}, nil
}

// ResolveLinkCard 匹配 github.com/{owner}/{repo}/(issues|pull)/{number} 链接并构造参考型 LinkCard（link.card@v1）。
func (g *githubBridge) ResolveLinkCard(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.ResolveLinkCardRequest) (*pluginv1.ResolveLinkCardResponse, error) {
	m := ghLinkRe.FindStringSubmatch(strings.TrimSpace(req.GetUrl()))
	if len(m) != 5 {
		return &pluginv1.ResolveLinkCardResponse{Matched: false}, nil
	}
	kindLabel := "Issue"
	if m[3] == "pull" {
		kindLabel = "Pull Request"
	}
	return &pluginv1.ResolveLinkCardResponse{
		Matched: true,
		Ok:      true,
		Card: &pluginv1.LinkCard{
			Template:     "reference",
			Label:        fmt.Sprintf("%s/%s", m[1], m[2]),
			End:          "#" + m[4],
			Title:        fmt.Sprintf("GitHub %s #%s", kindLabel, m[4]),
			Body:         fmt.Sprintf("仓库 %s/%s 的 %s 链接，经 github-bridge 解析。", m[1], m[2], kindLabel),
			Badges:       []*pluginv1.LinkCardBadge{{Text: kindLabel, Tone: "primary", Icon: "GitPullRequest"}},
			FooterText:   "github-bridge",
			CanonicalUrl: req.GetUrl(),
		},
	}, nil
}

// GetBoardStatus 向实况看板输出 GitHub Bridge 就绪状态行（board.status@v1）。
func (g *githubBridge) GetBoardStatus(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.GetBoardStatusRequest) (*pluginv1.GetBoardStatusResponse, error) {
	return &pluginv1.GetBoardStatusResponse{
		Items: []*pluginv1.BoardStatusItem{
			{Id: "github-bridge-ready", Label: "GitHub Bridge", Value: "ready", Tone: "primary"},
		},
	}, nil
}

// OnEvent 接收宿主推送的 events:workspace 变更事件后触发右侧视图静默刷新。
func (g *githubBridge) OnEvent(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.OnEventRequest) (*pluginv1.OnEventResponse, error) {
	var ack uint64
	workspaceChanged := false
	for _, ev := range req.GetEvents() {
		if ev.GetCursor() > ack {
			ack = ev.GetCursor()
		}
		if ev.GetDomain() == "events:workspace" {
			workspaceChanged = true
		}
	}
	if workspaceChanged && host != nil {
		_ = host.EmitUiEffect(ctx, &pluginv1.EmitUiEffectRequest{
			ViewId:      "main",
			RefreshView: true,
		})
	}
	return &pluginv1.OnEventResponse{Ok: true, AckCursor: ack}, nil
}

// SuggestCommitMessage 基于宿主提供的限长脱敏 Diff 摘要生成提交说明草稿（绝不直接触发提交）。
func (g *githubBridge) SuggestCommitMessage(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.SuggestCommitMessageRequest) (*pluginv1.SuggestCommitMessageResponse, error) {
	paths := req.GetChangedPaths()
	scope := strings.TrimSpace(req.GetMountAlias())
	if scope == "" {
		scope = "repo"
	}
	if len(paths) == 0 {
		return &pluginv1.SuggestCommitMessageResponse{
			Ok:      true,
			Subject: fmt.Sprintf("chore(%s): update workspace files", scope),
		}, nil
	}
	summary := paths[0]
	if len(paths) > 1 {
		summary = fmt.Sprintf("%s and %d more file(s)", paths[0], len(paths)-1)
	}
	bodyLines := make([]string, 0, min(len(paths), 8)+1)
	bodyLines = append(bodyLines, fmt.Sprintf("Branch: %s", req.GetBranch()))
	for i, p := range paths {
		if i >= 8 {
			bodyLines = append(bodyLines, fmt.Sprintf("- ... and %d more files", len(paths)-8))
			break
		}
		bodyLines = append(bodyLines, "- "+p)
	}
	return &pluginv1.SuggestCommitMessageResponse{
		Ok:      true,
		Subject: fmt.Sprintf("chore(%s): update %s", scope, summary),
		Body:    strings.Join(bodyLines, "\n"),
	}, nil
}

// ==============================
// 进程入口
// ==============================

func main() {
	impl := &githubBridge{}
	if err := pluginsdk.Serve(pluginsdk.ServeConfig{
		PluginID: "github-bridge",
		Version:  "0.1.0",
		ProvidedAbilities: []string{
			pluginsdk.AbilityAITools,
			pluginsdk.AbilityUIRightSide,
			pluginsdk.AbilityUISDUI,
			pluginsdk.AbilityLinkCard,
			pluginsdk.AbilityBoardStatus,
			pluginsdk.AbilityGitCommitMessage,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostHTTP,
			pluginsdk.AbilityHostSecret,
			pluginsdk.AbilityHostUiEffect,
			pluginsdk.AbilityHostGit,
			pluginsdk.AbilityHostStorage,
			pluginsdk.AbilityHostEvents,
		},
		Tools:         impl,
		Views:         impl,
		LinkCards:     impl,
		BoardStatus:   impl,
		Events:        impl,
		CommitMessage: impl,
		OnHandshake: func(ctx context.Context, host *pluginsdk.HostClient, _ *pluginv1.HandshakeRequest) error {
			if host != nil {
				if resp, err := host.Events().UpdateSubscription(ctx, &pluginv1.UpdateEventSubscriptionRequest{
					Domains: []string{"events:workspace"},
				}); err != nil || (resp != nil && !resp.GetOk()) {
					_, _ = host.Storage().EmitLog(ctx, &pluginv1.EmitPluginLogRequest{
						Level:   pluginv1.PluginLogLevel_PLUGIN_LOG_LEVEL_WARN,
						Message: fmt.Sprintf("github-bridge events:workspace subscription degraded: err=%v", err),
					})
				}
			}
			return nil
		},
	}); err != nil {
		os.Exit(1)
	}
}
