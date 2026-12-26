package main

import (
	"context"
	"strings"
	"testing"

	pluginv1 "github.com/VerdorAI/VerdorDaemon/gen/verdor/plugin/v1"
	"github.com/VerdorAI/VerdorDaemon/pkg/pluginsdk"
	"google.golang.org/grpc"
)

type stubHostCallbackClient struct {
	pluginv1.HostCallbackServiceClient
	secrets      map[string]string
	fetchedReqs  []*pluginv1.HttpFetchRequest
	statusToSend int32
	bodyToSend   string
}

func (s *stubHostCallbackClient) GetSecret(_ context.Context, req *pluginv1.GetSecretRequest, _ ...grpc.CallOption) (*pluginv1.GetSecretResponse, error) {
	val, ok := s.secrets[req.GetKey()]
	return &pluginv1.GetSecretResponse{Found: ok, Value: val}, nil
}

func (s *stubHostCallbackClient) HttpFetch(_ context.Context, req *pluginv1.HttpFetchRequest, _ ...grpc.CallOption) (*pluginv1.HttpFetchResponse, error) {
	s.fetchedReqs = append(s.fetchedReqs, req)
	code := s.statusToSend
	if code == 0 {
		code = 200
	}
	return &pluginv1.HttpFetchResponse{
		StatusCode: code,
		Body:       []byte(s.bodyToSend),
	}, nil
}

func TestValidateGitHubSlug(t *testing.T) {
	valid := []string{
		"VerdorAI",
		"VerdorPlugins",
		"repo.with_dots-and-dashes",
		"a",
		strings.Repeat("a", 100),
	}
	for _, slug := range valid {
		if !validateGitHubSlug(slug) {
			t.Errorf("expected slug %q to be valid", slug)
		}
	}

	invalid := []string{
		"",
		".",
		"..",
		"../../user/repos",
		"../orgs/VerdorAI",
		"VerdorAI/VerdorDaemon",
		"repo?per_page=100",
		"repo#fragment",
		"%2e%2e",
		"owner with space",
		strings.Repeat("a", 101),
	}
	for _, slug := range invalid {
		if validateGitHubSlug(slug) {
			t.Errorf("expected slug %q to be rejected", slug)
		}
	}
}

func TestGitHubBridgeCallTool_NormalRequests(t *testing.T) {
	stub := &stubHostCallbackClient{
		secrets:      map[string]string{"github_token": "test_pat_value"},
		statusToSend: 200,
		bodyToSend:   `{"number":42,"state":"open"}`,
	}
	host := pluginsdk.NewHostClient(stub, "session-token")
	bridge := &githubBridge{}

	prResp, err := bridge.CallTool(context.Background(), host, &pluginv1.CallToolRequest{
		ToolName:  "get_pull_request",
		InputJson: `{"owner":"VerdorAI","repo":"Verdor.Plugins_v1","number":42}`,
	})
	if err != nil {
		t.Fatalf("get_pull_request unexpected error: %v", err)
	}
	if !prResp.GetOk() {
		t.Fatalf("get_pull_request failed: %s", prResp.GetErrorMessage())
	}
	if len(stub.fetchedReqs) != 1 {
		t.Fatalf("expected 1 HttpFetch call, got %d", len(stub.fetchedReqs))
	}
	if got, want := stub.fetchedReqs[0].GetUrl(), "https://api.github.com/repos/VerdorAI/Verdor.Plugins_v1/pulls/42"; got != want {
		t.Fatalf("get_pull_request URL = %q, want %q", got, want)
	}
	if got, want := stub.fetchedReqs[0].GetHeaders()["Authorization"], "Bearer test_pat_value"; got != want {
		t.Fatalf("Authorization header = %q, want %q", got, want)
	}

	commentResp, err := bridge.CallTool(context.Background(), host, &pluginv1.CallToolRequest{
		ToolName:  "comment_issue",
		InputJson: `{"owner":"VerdorAI","repo":"VerdorPlugins","number":7,"body":"LGTM"}`,
	})
	if err != nil {
		t.Fatalf("comment_issue unexpected error: %v", err)
	}
	if !commentResp.GetOk() {
		t.Fatalf("comment_issue failed: %s", commentResp.GetErrorMessage())
	}
	if len(stub.fetchedReqs) != 2 {
		t.Fatalf("expected 2 HttpFetch calls, got %d", len(stub.fetchedReqs))
	}
	if got, want := stub.fetchedReqs[1].GetUrl(), "https://api.github.com/repos/VerdorAI/VerdorPlugins/issues/7/comments"; got != want {
		t.Fatalf("comment_issue URL = %q, want %q", got, want)
	}
}

func TestGitHubBridgeCallTool_BlocksPathTraversal(t *testing.T) {
	stub := &stubHostCallbackClient{
		secrets: map[string]string{"github_token": "sensitive_token"},
	}
	host := pluginsdk.NewHostClient(stub, "session-token")
	bridge := &githubBridge{}

	attacks := []struct {
		toolName string
		input    string
	}{
		{
			toolName: "get_pull_request",
			input:    `{"owner":"../../user/repos","repo":"x","number":1}`,
		},
		{
			toolName: "get_pull_request",
			input:    `{"owner":"VerdorAI","repo":"../../user/repos?","number":1}`,
		},
		{
			toolName: "get_pull_request",
			input:    `{"owner":"..","repo":".","number":1}`,
		},
		{
			toolName: "comment_issue",
			input:    `{"owner":"VerdorAI","repo":"../../user/repos","number":1,"body":"pwn"}`,
		},
		{
			toolName: "comment_issue",
			input:    `{"owner":"..","repo":"VerdorPlugins","number":1,"body":"pwn"}`,
		},
	}

	for _, tc := range attacks {
		resp, err := bridge.CallTool(context.Background(), host, &pluginv1.CallToolRequest{
			ToolName:  tc.toolName,
			InputJson: tc.input,
		})
		if err != nil {
			t.Fatalf("%s(%s) returned error: %v", tc.toolName, tc.input, err)
		}
		if resp.GetOk() {
			t.Fatalf("%s(%s) unexpectedly succeeded", tc.toolName, tc.input)
		}
	}

	if len(stub.fetchedReqs) != 0 {
		t.Fatalf("expected 0 outbound HttpFetch calls for traversal payloads, got %d", len(stub.fetchedReqs))
	}
}
