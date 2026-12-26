package main

import (
	"context"
	"reflect"
	"strings"
	"testing"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
)

func TestValidateContainerName(t *testing.T) {
	valid := []string{
		"a",
		"verdor-hub_1.0",
		"0123456789abcdef",
		strings.Repeat("c", 128),
	}
	for _, name := range valid {
		if !validateContainerName(name) {
			t.Errorf("expected container name %q to be valid", name)
		}
	}

	invalid := []string{
		"",
		"-t",
		"--help",
		"--time=0",
		".hidden",
		"_leading",
		"../escape",
		"name/with/slash",
		"name with space",
		"web;id",
		strings.Repeat("c", 129),
	}
	for _, name := range invalid {
		if validateContainerName(name) {
			t.Errorf("expected container name %q to be rejected", name)
		}
	}
}

func TestRestartContainerBlocksOptionInjectionAndUsesDoubleDash(t *testing.T) {
	var capturedArgs [][]string
	inspector := &dockerInspector{
		runRestart: func(_ context.Context, args ...string) ([]byte, error) {
			cp := append([]string(nil), args...)
			capturedArgs = append(capturedArgs, cp)
			return []byte("verdor-redis\n"), nil
		},
	}

	for _, badInput := range []string{
		`{}`,
		`{"container":""}`,
		`{"container":"   "}`,
		`{"container":"--help"}`,
		`{"container":"-t 100"}`,
		`{"container":"../evil"}`,
		`{"container":"redis;whoami"}`,
	} {
		resp, err := inspector.CallTool(context.Background(), nil, &pluginv1.CallToolRequest{
			ToolName:  "restart_container",
			InputJson: badInput,
		})
		if err != nil {
			t.Fatalf("unexpected error for %s: %v", badInput, err)
		}
		if resp.GetOk() {
			t.Fatalf("expected invalid input %s to be rejected", badInput)
		}
	}
	if len(capturedArgs) != 0 {
		t.Fatalf("expected 0 docker invocations for invalid inputs, got %d", len(capturedArgs))
	}

	okResp, err := inspector.CallTool(context.Background(), nil, &pluginv1.CallToolRequest{
		ToolName:  "restart_container",
		InputJson: `{"container":" verdor-redis_1.0 "}`,
	})
	if err != nil {
		t.Fatalf("unexpected error for valid container: %v", err)
	}
	if !okResp.GetOk() {
		t.Fatalf("expected valid container restart to succeed, got error: %s", okResp.GetErrorMessage())
	}
	wantArgs := []string{"restart", "--", "verdor-redis_1.0"}
	if len(capturedArgs) != 1 || !reflect.DeepEqual(capturedArgs[0], wantArgs) {
		t.Fatalf("docker invoked with %v, want %v", capturedArgs, wantArgs)
	}
}
