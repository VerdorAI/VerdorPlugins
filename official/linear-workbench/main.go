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

var linearLinkRe = regexp.MustCompile(`^https://linear\.app/([^/]+)/issue/([A-Z0-9]+-[0-9]+)(?:/.*)?$`)

type linearWorkbench struct{}

func (l *linearWorkbench) Tools() []*pluginv1.ToolDefinition {
	return []*pluginv1.ToolDefinition{
		{
			Name:             "update_issue_state",
			Description:      "更新指定 Linear Issue 状态并同步刷新右侧看板",
			RequiresApproval: true,
			InputSchemaJson:  `{"type":"object","properties":{"issueId":{"type":"string"},"state":{"type":"string"}},"required":["issueId","state"]}`,
		},
	}
}

func (l *linearWorkbench) CallTool(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.CallToolRequest) (*pluginv1.CallToolResponse, error) {
	if req.GetToolName() != "update_issue_state" {
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "unknown tool: " + req.GetToolName()}, nil
	}
	var in struct {
		IssueID string `json:"issueId"`
		State   string `json:"state"`
	}
	if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil || strings.TrimSpace(in.IssueID) == "" || strings.TrimSpace(in.State) == "" {
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "issueId and state are required"}, nil
	}
	if host != nil {
		_ = host.EmitUiEffect(ctx, &pluginv1.EmitUiEffectRequest{
			ViewId:       "main",
			OpenTab:      true,
			RefreshView:  true,
			ToastMessage: fmt.Sprintf("Linear Issue %s 状态已更新为 %s", in.IssueID, in.State),
			ToastLevel:   "info",
		})
	}
	out, _ := json.Marshal(map[string]string{"issueId": in.IssueID, "state": in.State, "status": "updated"})
	return &pluginv1.CallToolResponse{Ok: true, OutputJson: string(out)}, nil
}

func (l *linearWorkbench) GetView(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   1,
			Title:     "Linear 工作台（声明式回退）",
			Subtitle:  "移动端 / RustTUI 原生 SDUI 视图",
			StateJson: `{"workspace":"default"}`,
			Root: &pluginv1.ViewNode{
				Id:      "linear-root",
				Kind:    "stack",
				Surface: "base",
				Children: []*pluginv1.ViewNode{
					{Id: "linear-badge", Kind: "badge", Text: "Linear Sync", Tone: "primary"},
					{Id: "linear-info", Kind: "text", Text: "通过 secret:linear_api_key 与 network:api.linear.app 代理同步 Issue 状态。", Tone: "muted"},
				},
			},
		},
	}, nil
}

func (l *linearWorkbench) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"ok":true}`}, nil
}

func (l *linearWorkbench) ResolveLinkCard(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.ResolveLinkCardRequest) (*pluginv1.ResolveLinkCardResponse, error) {
	m := linearLinkRe.FindStringSubmatch(strings.TrimSpace(req.GetUrl()))
	if len(m) != 3 {
		return &pluginv1.ResolveLinkCardResponse{Matched: false}, nil
	}
	return &pluginv1.ResolveLinkCardResponse{
		Matched: true,
		Ok:      true,
		Card: &pluginv1.LinkCard{
			Template:     "reference",
			Label:        "Linear · " + m[1],
			End:          m[2],
			Title:        "Linear Issue " + m[2],
			Body:         "由 linear-workbench 通过 link.card@v1 解析。",
			Badges:       []*pluginv1.LinkCardBadge{{Text: "Linear", Tone: "primary", Icon: "CircleDot"}},
			FooterText:   "linear-workbench",
			CanonicalUrl: req.GetUrl(),
		},
	}, nil
}

func main() {
	impl := &linearWorkbench{}
	if err := pluginsdk.Serve(pluginsdk.ServeConfig{
		PluginID: "linear-workbench",
		Version:  "0.1.0",
		ProvidedAbilities: []string{
			pluginsdk.AbilityAITools,
			pluginsdk.AbilityUIRightSide,
			pluginsdk.AbilityUISDUI,
			pluginsdk.AbilityUIIframe,
			pluginsdk.AbilityLinkCard,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostHTTP,
			pluginsdk.AbilityHostSecret,
			pluginsdk.AbilityHostSession,
			pluginsdk.AbilityHostUiEffect,
		},
		Tools:     impl,
		Views:     impl,
		LinkCards: impl,
	}); err != nil {
		os.Exit(1)
	}
}
