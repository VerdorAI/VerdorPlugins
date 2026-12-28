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

// ==============================
// 私有链接匹配与插件实例
// ==============================

var linearLinkRe = regexp.MustCompile(`^https://linear\.app/([^/]+)/issue/([A-Z0-9]+-[0-9]+)(?:/.*)?$`)

// linearWorkbench 实现 Linear 工作台参考插件的多能力 Provider 契约（依据 spec/0005 与 design/0014）。
type linearWorkbench struct{}

// ==============================
// 导出能力接口实现（ToolProvider / ViewProvider / LinkCard / Slash / Mention / Events）
// ==============================

// Tools 返回本插件暴露的 AI 工具定义清单（需人工审批的 update_issue_state）。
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

// CallTool 校验 update_issue_state 入参并通过 [pluginsdk.HostClient.EmitUiEffect] 驱动右侧面板打开、刷新与提示。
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

// GetView 返回面向移动端与 RustTUI 的声明式 SDUI 回退视图文档（ui.sdui@v1）。
func (l *linearWorkbench) GetView(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   1,
			Title:     "Linear 工作台（声明式回退）",
			Subtitle:  "移动端 / RustTUI 原生 SDUI 视图 · 支持 /linear 与 @linear 协议扩展",
			StateJson: `{"workspace":"default"}`,
			Root: &pluginv1.ViewNode{
				Id:      "linear-root",
				Kind:    "stack",
				Surface: "base",
				Children: []*pluginv1.ViewNode{
					{Id: "linear-badge", Kind: "badge", Text: "Linear Sync", Tone: "primary"},
					{Id: "linear-info", Kind: "text", Text: "通过 secret:linear_api_key 与受控会话投递协同推进 Issue。", Tone: "muted"},
				},
			},
		},
	}, nil
}

// InvokeAction 处理 SDUI 视图交互动作并返回确认结果。
func (l *linearWorkbench) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"ok":true}`}, nil
}

// ResolveLinkCard 匹配 linear.app/{workspace}/issue/{issueId} 链接并解析参考型 LinkCard（link.card@v1）。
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

// ListSlashCommands 注册 /linear-workbench:linear 命名空间斜杠命令（command.slash@v1）。
func (l *linearWorkbench) ListSlashCommands(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.ListSlashCommandsRequest) (*pluginv1.ListSlashCommandsResponse, error) {
	return &pluginv1.ListSlashCommandsResponse{
		Commands: []*pluginv1.PluginSlashCommand{
			{
				Name:         "linear",
				Description:  "查询当前会话运行态并向队列投递 Linear Issue 协同指令",
				ArgumentHint: "<ISSUE-ID>",
			},
		},
	}, nil
}

// InvokeSlashCommand 落地「查 RuntimeState -> DeliverSessionTurn(ENQUEUE)」受控闭环。
func (l *linearWorkbench) InvokeSlashCommand(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.InvokeSlashCommandRequest) (*pluginv1.InvokeSlashCommandResponse, error) {
	issueID := strings.TrimSpace(req.GetArguments())
	if issueID == "" {
		issueID = "LIN-101"
	}
	if host == nil || strings.TrimSpace(req.GetSessionId()) == "" {
		return &pluginv1.InvokeSlashCommandResponse{
			Ok:             true,
			OutputMarkdown: fmt.Sprintf("已准备引用 Linear Issue `%s`。", issueID),
			ComposeQuote:   fmt.Sprintf("@linear:%s", issueID),
		}, nil
	}
	stateResp, _ := host.Session().GetRuntimeState(ctx, &pluginv1.GetSessionRuntimeStateRequest{
		SessionId: req.GetSessionId(),
	})
	dlvResp, dlvErr := host.Delivery().DeliverTurn(ctx, &pluginv1.DeliverSessionTurnRequest{
		SessionId:      req.GetSessionId(),
		Prompt:         fmt.Sprintf("请核查并推进 Linear Issue %s 的实现进展。", issueID),
		Intent:         pluginv1.PluginDeliveryIntent_PLUGIN_DELIVERY_INTENT_ENQUEUE,
		IdempotencyKey: "slash-" + strings.ToLower(issueID),
	})
	if dlvErr != nil {
		return &pluginv1.InvokeSlashCommandResponse{
			Ok:             true,
			OutputMarkdown: fmt.Sprintf("当前未授予自动投递权限，已为你生成 `%s` 引用草稿。", issueID),
			ComposeQuote:   fmt.Sprintf("@linear:%s", issueID),
		}, nil
	}
	return &pluginv1.InvokeSlashCommandResponse{
		Ok: true,
		OutputMarkdown: fmt.Sprintf(
			"已为 `%s` 提交受控投递（阶段：%s，投递编号：`%s`）。",
			issueID,
			stateResp.GetState().GetPhase(),
			dlvResp.GetDeliveryId(),
		),
	}, nil
}

// CompletePluginMention 提供 @linear:... 外部资源候选项（context.mention@v1）。
func (l *linearWorkbench) CompletePluginMention(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.CompletePluginMentionRequest) (*pluginv1.CompletePluginMentionResponse, error) {
	q := strings.ToUpper(strings.TrimSpace(req.GetQuery()))
	samples := []*pluginv1.PluginMentionCandidate{
		{Id: "LIN-101", Label: "LIN-101 开放插件 API 安全基座", Subtitle: "In Progress · High", InsertToken: "@linear:LIN-101", Icon: "CircleDot"},
		{Id: "LIN-102", Label: "LIN-102 事件路由器游标恢复", Subtitle: "Todo · Medium", InsertToken: "@linear:LIN-102", Icon: "CircleDot"},
	}
	out := make([]*pluginv1.PluginMentionCandidate, 0, len(samples))
	for _, s := range samples {
		if q == "" || strings.Contains(strings.ToUpper(s.GetId()+" "+s.GetLabel()), q) {
			out = append(out, s)
		}
	}
	return &pluginv1.CompletePluginMentionResponse{Candidates: out}, nil
}

// ResolvePluginMention 展开用户选中的 Linear Issue 供插入正文前预览。
func (l *linearWorkbench) ResolvePluginMention(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.ResolvePluginMentionRequest) (*pluginv1.ResolvePluginMentionResponse, error) {
	id := strings.TrimSpace(req.GetMentionId())
	if id == "" {
		id = "LIN-101"
	}
	return &pluginv1.ResolvePluginMentionResponse{
		Ok:              true,
		Title:           fmt.Sprintf("Linear Issue %s", id),
		PreviewMarkdown: fmt.Sprintf("**%s** · 来源：Linear 工作台\n\n将在插入消息后作为参考任务上下文附带给助手。", id),
		ResolvedContext: fmt.Sprintf("[Linear %s] Tracked issue reference from linear-workbench.", id),
	}, nil
}

// OnEvent 订阅 events:delivery 与 events:turn，在回合落定后拉取 GetSessionRecap 并落盘至私有存储。
func (l *linearWorkbench) OnEvent(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.OnEventRequest) (*pluginv1.OnEventResponse, error) {
	var ack uint64
	for _, ev := range req.GetEvents() {
		if ev.GetCursor() > ack {
			ack = ev.GetCursor()
		}
		if host != nil && ev.GetDomain() == "events:turn" && ev.GetSessionId() != "" {
			if recap, err := host.Session().GetRecap(ctx, &pluginv1.GetSessionRecapRequest{SessionId: ev.GetSessionId()}); err == nil && recap != nil && recap.GetFound() {
				val, _ := json.Marshal(map[string]string{
					"session_id": ev.GetSessionId(),
					"summary":    recap.GetRecap().GetSummary(),
				})
				_, _ = host.Storage().SetSetting(ctx, &pluginv1.SetSettingRequest{
					Key:       "last_recap",
					ValueJson: string(val),
				})
			}
		}
	}
	return &pluginv1.OnEventResponse{Ok: true, AckCursor: ack}, nil
}

// ==============================
// 进程入口
// ==============================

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
			pluginsdk.AbilityCommandSlash,
			pluginsdk.AbilityContextMention,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostHTTP,
			pluginsdk.AbilityHostSecret,
			pluginsdk.AbilityHostSession,
			pluginsdk.AbilityHostUiEffect,
			pluginsdk.AbilityHostStorage,
			pluginsdk.AbilityHostSessionRead,
			pluginsdk.AbilityHostSessionDelivery,
			pluginsdk.AbilityHostEvents,
		},
		Tools:         impl,
		Views:         impl,
		LinkCards:     impl,
		SlashCommands: impl,
		Mentions:      impl,
		Events:        impl,
		OnHandshake: func(ctx context.Context, host *pluginsdk.HostClient, _ *pluginv1.HandshakeRequest) error {
			if host != nil {
				if resp, err := host.Events().UpdateSubscription(ctx, &pluginv1.UpdateEventSubscriptionRequest{
					Domains: []string{"events:delivery", "events:turn"},
				}); err != nil || (resp != nil && !resp.GetOk()) {
					_, _ = host.Storage().EmitLog(ctx, &pluginv1.EmitPluginLogRequest{
						Level:   pluginv1.PluginLogLevel_PLUGIN_LOG_LEVEL_WARN,
						Message: fmt.Sprintf("linear-workbench event subscription degraded: err=%v", err),
					})
				}
			}
			return nil
		},
	}); err != nil {
		os.Exit(1)
	}
}
