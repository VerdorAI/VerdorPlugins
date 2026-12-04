package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
)

var ghLinkRe = regexp.MustCompile(`^https://github\.com/([^/]+)/([^/]+)/(issues|pull)/([0-9]+)$`)

// githubBridge 实现 GitHub 协同插件的核心 Provider 契约。
type githubBridge struct{}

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
	}
}

func (g *githubBridge) CallTool(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.CallToolRequest) (*pluginv1.CallToolResponse, error) {
	switch req.GetToolName() {
	case "get_pull_request":
		var in struct {
			Owner  string `json:"owner"`
			Repo   string `json:"repo"`
			Number int    `json:"number"`
		}
		if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil || in.Owner == "" || in.Repo == "" || in.Number <= 0 {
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
			Url:     fmt.Sprintf("https://api.github.com/repos/%s/%s/pulls/%d", in.Owner, in.Repo, in.Number),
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
		if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil || in.Owner == "" || in.Repo == "" || in.Number <= 0 || strings.TrimSpace(in.Body) == "" {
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
			Url:     fmt.Sprintf("https://api.github.com/repos/%s/%s/issues/%d/comments", in.Owner, in.Repo, in.Number),
			Headers: headers,
			Body:    bodyJSON,
		})
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: err.Error()}, nil
		}
		return &pluginv1.CallToolResponse{Ok: resp.GetStatusCode() < 400, OutputJson: string(resp.GetBody()), ErrorMessage: resp.GetErrorMessage()}, nil

	default:
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "unknown tool: " + req.GetToolName()}, nil
	}
}

func (g *githubBridge) GetView(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   1,
			Title:     "GitHub 协同桥",
			Subtitle:  "经宿主代理访问 api.github.com，凭据隔离于 github_token",
			StateJson: `{"configured":true}`,
			Root: &pluginv1.ViewNode{
				Id:      "gh-root",
				Kind:    "stack",
				Surface: "base",
				Children: []*pluginv1.ViewNode{
					{Id: "gh-badge", Kind: "badge", Text: "network:api.github.com", Tone: "primary"},
					{Id: "gh-tip", Kind: "text", Text: "贴入 GitHub PR/Issue 链接即可自动触发 LinkCard 解析，或在对话中调用 get_pull_request。", Tone: "muted"},
				},
			},
		},
	}, nil
}

func (g *githubBridge) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"status":"ok"}`}, nil
}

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

func (g *githubBridge) GetBoardStatus(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.GetBoardStatusRequest) (*pluginv1.GetBoardStatusResponse, error) {
	return &pluginv1.GetBoardStatusResponse{
		Items: []*pluginv1.BoardStatusItem{
			{Id: "github-bridge-ready", Label: "GitHub Bridge", Value: "ready", Tone: "primary"},
		},
	}, nil
}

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
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostHTTP,
			pluginsdk.AbilityHostSecret,
			pluginsdk.AbilityHostUiEffect,
		},
		Tools:       impl,
		Views:       impl,
		LinkCards:   impl,
		BoardStatus: impl,
	}); err != nil {
		os.Exit(1)
	}
}
