package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"regexp"
	"strings"
	"time"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
)

// ==============================
// 私有数据结构与校验辅助
// ==============================

type containerSummary struct {
	ID     string `json:"ID"`     // 容器短 ID
	Names  string `json:"Names"`  // 容器名称
	Image  string `json:"Image"`  // 容器镜像名与标签
	Status string `json:"Status"` // 人类可读运行状态描述（如 Up 2 hours）
	State  string `json:"State"`  // 规范化状态（running / exited 等）
}

var containerNameRe = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`)

// validateContainerName 校验 Docker 容器名称或 ID，拒绝空串、前导短横线参数注入与非法字符。
func validateContainerName(name string) bool {
	if name == "" || strings.HasPrefix(name, "-") {
		return false
	}
	return containerNameRe.MatchString(name)
}

// dockerInspector 实现 Docker 容器巡检插件的全套 Ability Provider 接口（依据 spec/0005 与 design/0014）。
type dockerInspector struct {
	runRestart func(ctx context.Context, args ...string) ([]byte, error) // 可选测试注入的重启命令执行器，为空时调用本机 docker CLI
}

func listDockerContainers(ctx context.Context, includeAll bool) ([]containerSummary, error) {
	cctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()

	args := []string{"ps", "--format", "{{json .}}"}
	if includeAll {
		args = []string{"ps", "-a", "--format", "{{json .}}"}
	}
	cmd := exec.CommandContext(cctx, "docker", args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		msg := strings.TrimSpace(stderr.String())
		if msg == "" {
			msg = err.Error()
		}
		return nil, fmt.Errorf("docker ps failed: %s", msg)
	}

	var out []containerSummary
	for _, line := range strings.Split(strings.TrimSpace(stdout.String()), "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		var item containerSummary
		if json.Unmarshal([]byte(line), &item) == nil {
			out = append(out, item)
		}
	}
	return out, nil
}

// ==============================
// 导出能力接口实现（ToolProvider / ViewProvider / TuiCanvasProvider / BoardStatusProvider）
// ==============================

// Tools 返回本插件暴露的 AI 工具定义清单（只读 list_containers 与需人工审批的 restart_container）。
func (d *dockerInspector) Tools() []*pluginv1.ToolDefinition {
	return []*pluginv1.ToolDefinition{
		{
			Name:             "list_containers",
			Description:      "列举本机 Docker 容器状态、镜像与端口映射",
			RequiresApproval: false,
			InputSchemaJson:  `{"type":"object","properties":{"all":{"type":"boolean"}}}`,
		},
		{
			Name:             "restart_container",
			Description:      "重启指定 Docker 容器（须人工审批）",
			RequiresApproval: true,
			InputSchemaJson:  `{"type":"object","properties":{"container":{"type":"string"}},"required":["container"]}`,
		},
	}
}

// CallTool 分发执行 list_containers（5 秒超时）与 restart_container（15 秒超时，校验容器名并经 "--" 隔离参数，
// 成功后通过 [pluginsdk.HostClient.EmitUiEffect] 刷新视图并弹出提示）。
func (d *dockerInspector) CallTool(ctx context.Context, host *pluginsdk.HostClient, req *pluginv1.CallToolRequest) (*pluginv1.CallToolResponse, error) {
	switch req.GetToolName() {
	case "list_containers":
		var in struct {
			All bool `json:"all"`
		}
		_ = json.Unmarshal([]byte(req.GetInputJson()), &in)
		items, err := listDockerContainers(ctx, in.All)
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: err.Error()}, nil
		}
		raw, _ := json.Marshal(items)
		return &pluginv1.CallToolResponse{Ok: true, OutputJson: string(raw)}, nil

	case "restart_container":
		var in struct {
			Container string `json:"container"`
		}
		if err := json.Unmarshal([]byte(req.GetInputJson()), &in); err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "container is required"}, nil
		}
		container := strings.TrimSpace(in.Container)
		if !validateContainerName(container) {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "invalid container name"}, nil
		}
		cctx, cancel := context.WithTimeout(ctx, 15*time.Second)
		defer cancel()
		runFn := d.runRestart
		if runFn == nil {
			runFn = func(execCtx context.Context, args ...string) ([]byte, error) {
				return exec.CommandContext(execCtx, "docker", args...).CombinedOutput()
			}
		}
		out, err := runFn(cctx, "restart", "--", container)
		if err != nil {
			return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: fmt.Sprintf("%v: %s", err, strings.TrimSpace(string(out)))}, nil
		}
		if host != nil {
			_ = host.EmitUiEffect(ctx, &pluginv1.EmitUiEffectRequest{
				ViewId:       "main",
				RefreshView:  true,
				ToastMessage: fmt.Sprintf("已重启容器 %s", container),
				ToastLevel:   "info",
			})
		}
		return &pluginv1.CallToolResponse{Ok: true, OutputJson: fmt.Sprintf(`{"restarted":%q}`, container)}, nil

	default:
		return &pluginv1.CallToolResponse{Ok: false, ErrorMessage: "unknown tool: " + req.GetToolName()}, nil
	}
}

// GetView 返回采用纯语义 Token 构建的 Docker 容器巡检声明式 SDUI 视图文档（ui.sdui@v1）。
func (d *dockerInspector) GetView(ctx context.Context, _ *pluginsdk.HostClient, req *pluginv1.GetViewRequest) (*pluginv1.GetViewResponse, error) {
	items, err := listDockerContainers(ctx, true)
	errText := ""
	if err != nil {
		errText = err.Error()
	}
	stateBytes, _ := json.Marshal(map[string]any{
		"containers": items,
		"error":      errText,
	})
	return &pluginv1.GetViewResponse{
		Document: &pluginv1.ViewDocument{
			ViewId:    req.GetViewId(),
			DataRev:   uint64(time.Now().Unix()),
			Title:     "Docker 容器巡检",
			Subtitle:  "本机容器运行态与快速巡检",
			StateJson: string(stateBytes),
			Root: &pluginv1.ViewNode{
				Id:      "docker-root",
				Kind:    "stack",
				Surface: "base",
				Children: []*pluginv1.ViewNode{
					{Id: "docker-count", Kind: "stat", Label: "容器总数", Text: "{{len(state.containers)}}", Tone: "primary"},
					{
						Id:        "docker-table",
						Kind:      "table",
						StateKey:  "containers",
						PropsJson: `{"row_key":"ID","columns":[{"key":"Names","label":"名称"},{"key":"Image","label":"镜像"},{"key":"State","label":"状态"}]}`,
					},
				},
			},
		},
	}, nil
}

// InvokeAction 处理 SDUI 界面触发的交互动作并返回确认结果。
func (d *dockerInspector) InvokeAction(_ context.Context, _ *pluginsdk.HostClient, _ *pluginv1.InvokeActionRequest) (*pluginv1.InvokeActionResponse, error) {
	return &pluginv1.InvokeActionResponse{Ok: true, ResultJson: `{"ok":true}`}, nil
}

// RenderTui 为 VerdorCLI RustTUI 渲染当前本机全部 Docker 容器的纯字符巡检帧（ui.tui_canvas@v1）。
func (d *dockerInspector) RenderTui(ctx context.Context, _ *pluginsdk.HostClient, req *pluginv1.RenderTuiRequest) (*pluginv1.RenderTuiResponse, error) {
	items, err := listDockerContainers(ctx, true)
	var b strings.Builder
	fmt.Fprintf(&b, "Docker Inspector (%dx%d)\n", req.GetCols(), req.GetRows())
	b.WriteString("────────────────────────────────────────\n")
	if err != nil {
		fmt.Fprintf(&b, "Error: %s\n", err.Error())
	} else if len(items) == 0 {
		b.WriteString("(no containers)\n")
	} else {
		for _, c := range items {
			fmt.Fprintf(&b, "  %-18s %-20s %s\n", c.Names, c.State, c.Image)
		}
	}
	return &pluginv1.RenderTuiResponse{
		FrameRev:  1,
		AnsiFrame: b.String(),
	}, nil
}

// GetBoardStatus 向实况看板推送当前运行中容器计数（board.status@v1）；Docker 不可用时降级返回 unavailable。
func (d *dockerInspector) GetBoardStatus(ctx context.Context, _ *pluginsdk.HostClient, _ *pluginv1.GetBoardStatusRequest) (*pluginv1.GetBoardStatusResponse, error) {
	items, err := listDockerContainers(ctx, false)
	if err != nil {
		return &pluginv1.GetBoardStatusResponse{
			Items: []*pluginv1.BoardStatusItem{
				{Id: "docker-daemon", Label: "Docker", Value: "unavailable", Tone: "muted"},
			},
		}, nil
	}
	return &pluginv1.GetBoardStatusResponse{
		Items: []*pluginv1.BoardStatusItem{
			{Id: "docker-running", Label: "Docker", Value: fmt.Sprintf("%d running", len(items)), Tone: "primary"},
		},
	}, nil
}

// ==============================
// 进程入口
// ==============================

func main() {
	impl := &dockerInspector{}
	if err := pluginsdk.Serve(pluginsdk.ServeConfig{
		PluginID: "docker-inspector",
		Version:  "0.1.0",
		ProvidedAbilities: []string{
			pluginsdk.AbilityAITools,
			pluginsdk.AbilityUIRightSide,
			pluginsdk.AbilityUISDUI,
			pluginsdk.AbilityUITuiCanvas,
			pluginsdk.AbilityBoardStatus,
		},
		UsedAbilities: []string{
			pluginsdk.AbilityHostUiEffect,
		},
		Tools:       impl,
		Views:       impl,
		TuiCanvas:   impl,
		BoardStatus: impl,
	}); err != nil {
		os.Exit(1)
	}
}
