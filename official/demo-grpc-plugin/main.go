package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"sync"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
)

// ==============================
// 内部数据结构与插件实例
// ==============================

type taskItem struct {
	ID     string `json:"id"`     // 任务唯一编号（例如 TASK-1）
	Title  string `json:"title"`  // 任务标题
	Status string `json:"status"` // 任务状态（open 或 done）
}

// demoGrpcPlugin 在单个实例内实现全套参考 Ability Provider 接口。
type demoGrpcPlugin struct {
	mu       sync.Mutex // 保护任务列表、版本计数与终端游标并发安全
	tasks    []taskItem // 内存维护的演示任务列表
	dataRev  uint64     // SDUI 视图数据版本号，随任务变更单调递增
	frameRev uint64     // TUI 画布帧版本号，用于判断是否输出差分脏行
	cursor   int        // TUI 列表当前高亮行索引
}

func newDemoGrpcPlugin() *demoGrpcPlugin {
	return &demoGrpcPlugin{
		dataRev: 1,
		tasks: []taskItem{
			{ID: "TASK-1", Title: "验证 Verdor 开放 Ability 契约", Status: "done"},
			{ID: "TASK-2", Title: "测试 SDUI 缓存协商 NOT_MODIFIED", Status: "open"},
			{ID: "TASK-3", Title: "核对日和/墨竹主题同步换肤", Status: "open"},
		},
	}
}

// ==============================
// 导出 ToolProvider 接口实现
// ==============================

// Tools 返回本插件暴露的 AI 工具定义清单（只读 list_tasks 与需人工审批的 create_task）。
func (p *demoGrpcPlugin) Tools() []*pluginv1.ToolDefinition {
	return []*pluginv1.ToolDefinition{
		{
			Name:             "list_tasks",
			Description:      "List tasks managed by demo-grpc-plugin",
			RequiresApproval: false,
			InputSchemaJson:  `{"type":"object","properties":{"status":{"type":"string"}}}`,
		},
		{
			Name:             "create_task",
			Description:      "Create a task and emit a live ViewPatch + open_tab UI effect",
			RequiresApproval: true,
			InputSchemaJson:  `{"type":"object","properties":{"title":{"type":"string"}},"required":["title"]}`,
		},
	}
}

// CallTool 分发执行 list_tasks 与 create_task；执行期上报实时进度（design/0097），
// 终态返回结构化时间线动作卡，并在创建任务后通过 [pluginsdk.HostClient.EmitUiEffect] 推送增量补丁。
func (p *demoGrpcPlugin) CallTool(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.CallToolRequest) (*pluginv1.CallToolResponse, error) {
	execID := strings.TrimSpace(req.GetExecutionId())
	switch req.GetToolName() {
	case "list_tasks":
		if host != nil && execID != "" {
			pct := int32(50)
			_, _ = host.ReportToolProgress(ctx, &pluginv1.ReportToolProgressRequest{
				ExecutionId: execID,
				Headline:    "正在读取示例任务列表",
				Icon:        "layers",
				Tone:        "primary",
				Percent:     &pct,
				CurrentStep: 1,
				TotalSteps:  1,
			})
		}
		p.mu.Lock()
		snapshot := append([]taskItem(nil), p.tasks...)
		raw, _ := json.Marshal(snapshot)
		p.mu.Unlock()
		openCount := 0
		for _, t := range snapshot {
			if t.Status == "open" {
				openCount++
			}
		}
		return &pluginv1.CallToolResponse{
			Ok:         true,
			OutputJson: string(raw),
			TimelineCard: &pluginv1.PluginTimelineCard{
				Title:    fmt.Sprintf("已获取 %d 项示例任务", len(snapshot)),
				Subtitle: "Demo 工作台",
				Icon:     "layers",
				Tone:     "done",
				Badges: []*pluginv1.PluginTimelineBadge{
					{Label: fmt.Sprintf("进行中 %d", openCount), Tone: "primary"},
					{Label: fmt.Sprintf("总计 %d", len(snapshot)), Tone: "muted"},
				},
				Actions: []*pluginv1.PluginTimelineAction{
					{
						Id:       "open-demo-main",
						Label:    "打开工作台",
						Icon:     "external-link",
						Tone:     "primary",
						Kind:     "open_view",
						TargetId: "main",
					},
				},
			},
		}, nil

	case "create_task":
		var in struct {
			Title string `json:"title"` // 待创建任务标题
		}
		_ = json.Unmarshal([]byte(req.GetInputJson()), &in)
		title := strings.TrimSpace(in.Title)
		if title == "" {
			title = "AI 创建的新任务"
		}
		if host != nil && execID != "" {
			pct := int32(40)
			_, _ = host.ReportToolProgress(ctx, &pluginv1.ReportToolProgressRequest{
				ExecutionId: execID,
				Headline:    "正在创建示例任务",
				DetailText:  title,
				Icon:        "check-circle",
				Tone:        "primary",
				Percent:     &pct,
				CurrentStep: 1,
				TotalSteps:  2,
				Steps: []*pluginv1.PluginTimelineProgressStep{
					{Id: "write", Label: "写入任务记录", Status: "running"},
					{Id: "sync", Label: "同步工作台视图", Status: "pending"},
				},
			})
		}

		p.mu.Lock()
		p.dataRev++
		item := taskItem{
			ID:     fmt.Sprintf("TASK-%d", len(p.tasks)+1),
			Title:  title,
			Status: "open",
		}
		p.tasks = append(p.tasks, item)
		rev := p.dataRev
		p.mu.Unlock()

		itemJSON, _ := json.Marshal([]taskItem{item})
		if host != nil {
			_ = host.EmitUiEffect(ctx, &pluginv1.EmitUiEffectRequest{
				ViewId:       "main",
				OpenTab:      true,
				RefreshView:  true,
				ToastMessage: fmt.Sprintf("已创建任务 %s：%s", item.ID, item.Title),
				ToastLevel:   "info",
				Patches: []*pluginv1.ViewPatch{
					{
						DataRev:     rev,
						Op:          "append_items",
						Path:        "/tasks",
						PayloadJson: string(itemJSON),
					},
				},
			})
		}
		outJSON, _ := json.Marshal(item)
		return &pluginv1.CallToolResponse{
			Ok:         true,
			OutputJson: string(outJSON),
			TimelineCard: &pluginv1.PluginTimelineCard{
				Title:    fmt.Sprintf("已创建任务 %s", item.ID),
				Subtitle: item.Title,
				Icon:     "check-circle",
				Tone:     "done",
				Badges: []*pluginv1.PluginTimelineBadge{
					{Label: "Open", Tone: "primary"},
				},
				Fields: []*pluginv1.PluginTimelineField{
					{Label: "编号", Value: item.ID, Monospace: true},
					{Label: "状态", Value: item.Status},
				},
				Actions: []*pluginv1.PluginTimelineAction{
					{
						Id:       "open-demo-workbench",
						Label:    "在右侧查看",
						Icon:     "external-link",
						Tone:     "primary",
						Kind:     "open_view",
						TargetId: "main",
					},
				},
			},
		}, nil

	default:
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "unknown tool: " + req.GetToolName()}, nil
	}
}

// ==============================
// 导出 ViewProvider 接口实现
// ==============================

// GetView 返回当前任务看板的声明式 SDUI 视图文档（ui.sdui@v1），按 slot 区分主面板与详情 Sheet 标题。
func (p *demoGrpcPlugin) GetView(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	p.mu.Lock()
	defer p.mu.Unlock()

	stateBytes, _ := json.Marshal(map[string]any{
		"activeTab": "all",
		"tasks":     p.tasks,
		"slot":      req.GetSlot(),
	})

	title := "Demo 工作台"
	if req.GetSlot() == "sheet" {
		title = "Demo 工作台 · 详情 Sheet"
	}

	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   p.dataRev,
			Title:     title,
			Subtitle:  "go-grpc-plugins · 四端原生 SDUI + 缓存协商",
			StateJson: string(stateBytes),
			Root: &pluginv1.ViewNode{
				Id:        "root",
				Kind:      "stack",
				Surface:   "base",
				PropsJson: `{"direction":"col"}`,
				Children: []*pluginv1.ViewNode{
					{
						Id:        "summary-row",
						Kind:      "stack",
						PropsJson: `{"direction":"row"}`,
						Children: []*pluginv1.ViewNode{
							{Id: "badge-runtime", Kind: "badge", Text: "gRPC Runtime", Tone: "primary"},
							{Id: "stat-total", Kind: "stat", Label: "任务总数", Text: "{{len(state.tasks)}}", Tone: "amber"},
						},
					},
					{
						Id:        "task-table",
						Kind:      "table",
						StateKey:  "tasks",
						ActionId:  "open_task_detail",
						PropsJson: `{"row_key":"id","columns":[{"key":"id","label":"ID"},{"key":"title","label":"任务"},{"key":"status","label":"状态"}]}`,
					},
				},
			},
			FooterActions: []*pluginv1.ViewNode{
				{
					Id:         "btn-add-sample",
					Kind:       "button",
					Label:      "新增演示任务",
					Tone:       "primary",
					ActionId:   "add_sample",
					ActionKind: "call_plugin_action",
				},
			},
		},
	}, nil
}

// InvokeAction 处理 open_task_detail（展开详情 Sheet）与 add_sample（增量追加任务并返回 ViewPatch）交互动作。
func (p *demoGrpcPlugin) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	switch req.GetActionId() {
	case "open_task_detail":
		var row taskItem
		_ = json.Unmarshal([]byte(req.GetPayloadJson()), &row)
		return &pluginv1.InvokeActionResponse{
			Ok:          true,
			OpenSheet:   true,
			FocusItemId: row.ID,
			ResultJson:  req.GetPayloadJson(),
		}, nil
	case "add_sample":
		p.mu.Lock()
		p.dataRev++
		item := taskItem{
			ID:     fmt.Sprintf("TASK-%d", len(p.tasks)+1),
			Title:  fmt.Sprintf("通过 SDUI 按钮新增 #%d", p.dataRev),
			Status: "open",
		}
		p.tasks = append(p.tasks, item)
		rev := p.dataRev
		p.mu.Unlock()
		payload, _ := json.Marshal([]taskItem{item})
		return &pluginv1.InvokeActionResponse{
			Ok: true,
			Patches: []*pluginv1.ViewPatch{
				{DataRev: rev, Op: "append_items", Path: "/tasks", PayloadJson: string(payload)},
			},
		}, nil
	default:
		return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"handled":true}`}, nil
	}
}

// ==============================
// 导出 LinkCard、TUI、看板、事件与斜杠命令实现
// ==============================

// ResolveLinkCard 匹配 https://demo.verdor.dev/tasks/{taskId} 并构造参考型 LinkCard（link.card@v1）。
func (p *demoGrpcPlugin) ResolveLinkCard(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.ResolveLinkCardRequest) (*pluginv1.ResolveLinkCardResponse, error) {
	if !strings.HasPrefix(req.GetUrl(), "https://demo.verdor.dev/tasks/") {
		return &pluginv1.ResolveLinkCardResponse{Matched: false}, nil
	}
	taskID := strings.TrimPrefix(req.GetUrl(), "https://demo.verdor.dev/tasks/")
	return &pluginv1.ResolveLinkCardResponse{
		Matched: true,
		Ok:      true,
		Card: &pluginv1.LinkCard{
			Template: "reference",
			Label:    "Demo Task",
			End:      taskID,
			Title:    fmt.Sprintf("任务 %s", taskID),
			Body:     "由外部 demo-grpc-plugin 通过 link.card@v1 实时解析。",
			Badges: []*pluginv1.LinkCardBadge{
				{Text: "gRPC", Tone: "primary", Icon: "Plug"},
			},
			FooterText:   "demo-grpc-plugin",
			CanonicalUrl: req.GetUrl(),
		},
	}, nil
}

// RenderTui 为 VerdorCLI RustTUI 渲染任务列表字符帧，响应 j/k/Up/Down 移动游标并在后续帧仅返回 dirty_rows 差分（ui.tui_canvas@v1）。
func (p *demoGrpcPlugin) RenderTui(_ context.Context, _ *pluginsdk.HostClient, req *pluginv1.RenderTuiRequest) (*pluginv1.RenderTuiResponse, error) {
	p.mu.Lock()
	defer p.mu.Unlock()

	if req.GetKeyEvent() == "Char('j')" || req.GetKeyEvent() == "Down" {
		if p.cursor+1 < len(p.tasks) {
			p.cursor++
		}
	} else if req.GetKeyEvent() == "Char('k')" || req.GetKeyEvent() == "Up" {
		if p.cursor > 0 {
			p.cursor--
		}
	}
	p.frameRev++

	// 当客户端已完成首帧渲染时，仅下发发生变化的脏行以降低终端重绘开销。
	if req.GetLastFrameRev() > 0 {
		return &pluginv1.RenderTuiResponse{
			FrameRev: p.frameRev,
			DirtyRows: []*pluginv1.TuiDirtyRow{
				{
					Row:      2,
					AnsiLine: fmt.Sprintf("  ▶ Active Row: %d / %d (%s)", p.cursor+1, len(p.tasks), p.tasks[p.cursor].Title),
				},
			},
		}, nil
	}

	var b strings.Builder
	fmt.Fprintf(&b, "Verdor Demo TUI Canvas (%dx%d)\n", req.GetCols(), req.GetRows())
	b.WriteString("────────────────────────────────────────\n")
	fmt.Fprintf(&b, "  ▶ Active Row: %d / %d (%s)\n", p.cursor+1, len(p.tasks), p.tasks[p.cursor].Title)
	for i, t := range p.tasks {
		marker := " "
		if i == p.cursor {
			marker = ">"
		}
		fmt.Fprintf(&b, "%s [%s] %s (%s)\n", marker, t.ID, t.Title, t.Status)
	}
	return &pluginv1.RenderTuiResponse{
		FrameRev:  p.frameRev,
		AnsiFrame: b.String(),
	}, nil
}

// GetBoardStatus 统计未完成任务数并向实况看板返回紧凑状态行（board.status@v1）。
func (p *demoGrpcPlugin) GetBoardStatus(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.GetBoardStatusRequest) (*pluginv1.GetBoardStatusResponse, error) {
	p.mu.Lock()
	openCount := 0
	for _, t := range p.tasks {
		if t.Status != "done" {
			openCount++
		}
	}
	p.mu.Unlock()
	return &pluginv1.GetBoardStatusResponse{
		Items: []*pluginv1.BoardStatusItem{
			{
				Id:    "demo-tasks",
				Label: "Demo Tasks",
				Value: fmt.Sprintf("%d open", openCount),
				Tone:  "primary",
			},
		},
	}, nil
}

// OnEvent 接收宿主推送的订阅事件批，确认最大游标并经 host.storage@v1 上报结构化日志（host.events@v1）。
func (p *demoGrpcPlugin) OnEvent(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.OnEventRequest) (*pluginv1.OnEventResponse, error) {
	var ack uint64
	for _, ev := range req.GetEvents() {
		if ev.GetCursor() > ack {
			ack = ev.GetCursor()
		}
	}
	if host != nil && ack > 0 {
		_, _ = host.Storage().EmitLog(ctx, &pluginv1.EmitPluginLogRequest{
			Level:   pluginv1.PluginLogLevel_PLUGIN_LOG_LEVEL_INFO,
			Message: fmt.Sprintf("demo-grpc-plugin acknowledged events through cursor %d", ack),
		})
	}
	return &pluginv1.OnEventResponse{Ok: true, AckCursor: ack}, nil
}

// ListSlashCommands 注册 /demo-grpc-plugin:tasks 命名空间斜杠命令（command.slash@v1）。
func (p *demoGrpcPlugin) ListSlashCommands(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.ListSlashCommandsRequest) (*pluginv1.ListSlashCommandsResponse, error) {
	return &pluginv1.ListSlashCommandsResponse{
		Commands: []*pluginv1.PluginSlashCommand{
			{Name: "tasks", Description: "列出 Demo 工作台中的任务并保存最近访问游标", ArgumentHint: "[filter]"},
		},
	}, nil
}

// InvokeSlashCommand 将筛选参数写入插件私有设置（storage:own）并返回当前任务总数摘要。
func (p *demoGrpcPlugin) InvokeSlashCommand(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.InvokeSlashCommandRequest) (*pluginv1.InvokeSlashCommandResponse, error) {
	if host != nil {
		val, _ := json.Marshal(map[string]string{"last_filter": strings.TrimSpace(req.GetArguments())})
		setResp, err := host.Storage().SetSetting(ctx, &pluginv1.SetSettingRequest{
			Key:       "last_slash_filter",
			ValueJson: string(val),
		})
		if err != nil || (setResp != nil && !setResp.GetOk()) {
			errMsg := "failed to persist last_slash_filter"
			if err != nil {
				errMsg = err.Error()
			} else if setResp != nil && setResp.GetError() != nil {
				errMsg = setResp.GetError().GetMessage()
			}
			return &pluginv1.InvokeSlashCommandResponse{
				Ok:           false,
				ErrorMessage: errMsg,
			}, nil
		}
	}
	p.mu.Lock()
	count := len(p.tasks)
	p.mu.Unlock()
	return &pluginv1.InvokeSlashCommandResponse{
		Ok:             true,
		OutputMarkdown: fmt.Sprintf("Demo 工作台当前共有 **%d** 条任务。", count),
	}, nil
}

// ==============================
// 进程入口
// ==============================

func main() {
	impl := newDemoGrpcPlugin()
	if err := pluginsdk.Serve(pluginsdk.ServeConfig{
		PluginID: "demo-grpc-plugin",
		Version:  "0.1.0",
		ProvidedAbilities: []string{
			pluginsdk.AbilityAITools,
			pluginsdk.AbilityUIRightSide,
			pluginsdk.AbilityUISDUI,
			pluginsdk.AbilityUIIframe,
			pluginsdk.AbilityUITuiCanvas,
			pluginsdk.AbilityLinkCard,
			pluginsdk.AbilityBoardStatus,
			pluginsdk.AbilityCommandSlash,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostSecret,
			pluginsdk.AbilityHostSession,
			pluginsdk.AbilityHostUiEffect,
			pluginsdk.AbilityHostStorage,
			pluginsdk.AbilityHostEvents,
		},
		Tools:         impl,
		Views:         impl,
		LinkCards:     impl,
		TuiCanvas:     impl,
		BoardStatus:   impl,
		Events:        impl,
		SlashCommands: impl,
		OnHandshake: func(ctx context.Context, host *pluginsdk.HostClient, _ *pluginv1.HandshakeRequest) error {
			if host != nil {
				if resp, err := host.Events().UpdateSubscription(ctx, &pluginv1.UpdateEventSubscriptionRequest{
					Domains: []string{"events:turn"},
				}); err != nil || (resp != nil && !resp.GetOk()) {
					_, _ = host.Storage().EmitLog(ctx, &pluginv1.EmitPluginLogRequest{
						Level:   pluginv1.PluginLogLevel_PLUGIN_LOG_LEVEL_WARN,
						Message: fmt.Sprintf("demo-grpc-plugin events:turn subscription degraded: err=%v", err),
					})
				}
			}
			return nil
		},
	}); err != nil {
		os.Exit(1)
	}
}
