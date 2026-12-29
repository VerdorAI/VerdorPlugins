//go:build wasm

package main

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"strings"
	"unsafe"
)

// ==============================
// 私有宿主导入函数与线性内存桥接
// ==============================

//go:wasmimport verdor host_http_fetch
func hostHTTPFetch(reqPtr, reqLen uint32) uint64

//go:wasmimport verdor host_set_setting
func hostSetSetting(reqPtr, reqLen uint32) uint64

//go:wasmimport verdor host_emit_plugin_log
func hostEmitPluginLog(reqPtr, reqLen uint32) uint64

//go:wasmimport verdor host_update_event_subscription
func hostUpdateEventSubscription(reqPtr, reqLen uint32) uint64

//go:wasmimport verdor host_report_tool_progress
func hostReportToolProgress(reqPtr, reqLen uint32) uint64

// allocStore 保持当前由 verdorAlloc 分配且尚未被 verdorFree 释放的切片引用，
// 防止 Go 垃圾回收器在宿主或插件跨越 ABI 读写线性内存期间回收底层缓冲区。
var allocStore = map[uint32][]byte{}

// verdorAlloc 在 WASM 线性内存中分配 size 字节并返回基地址指针。
// 当 size 为 0 时返回 0。
//
//go:wasmexport verdor_alloc
func verdorAlloc(size uint32) uint32 {
	if size == 0 {
		return 0
	}
	buf := make([]byte, size)
	ptr := uint32(uintptr(unsafe.Pointer(&buf[0])))
	allocStore[ptr] = buf
	return ptr
}

// verdorFree 释放先前由 verdorAlloc 分配的内存块引用以便垃圾回收。
//
//go:wasmexport verdor_free
func verdorFree(ptr, _ uint32) {
	delete(allocStore, ptr)
}

func readGuestBytes(ptr, length uint32) []byte {
	if ptr == 0 || length == 0 {
		return nil
	}
	return unsafe.Slice((*byte)(unsafe.Pointer(uintptr(ptr))), length)
}

func packBytes(raw []byte) uint64 {
	if len(raw) == 0 {
		return 0
	}
	ptr := verdorAlloc(uint32(len(raw)))
	copy(allocStore[ptr], raw)
	return (uint64(ptr) << 32) | uint64(len(raw))
}

// ==============================
// 私有零反射 Protobuf 线协议辅助函数
// ==============================

func appendTag(dst []byte, fieldNum uint32, wireType byte) []byte {
	return binary.AppendUvarint(dst, uint64(fieldNum)<<3|uint64(wireType))
}

func appendBool(dst []byte, fieldNum uint32, v bool) []byte {
	if !v {
		return dst
	}
	dst = appendTag(dst, fieldNum, 0)
	return append(dst, 1)
}

func appendVarint(dst []byte, fieldNum uint32, v uint64) []byte {
	if v == 0 {
		return dst
	}
	dst = appendTag(dst, fieldNum, 0)
	return binary.AppendUvarint(dst, v)
}

func appendString(dst []byte, fieldNum uint32, s string) []byte {
	if s == "" {
		return dst
	}
	dst = appendTag(dst, fieldNum, 2)
	dst = binary.AppendUvarint(dst, uint64(len(s)))
	return append(dst, s...)
}

func appendBytesField(dst []byte, fieldNum uint32, b []byte) []byte {
	if len(b) == 0 {
		return dst
	}
	dst = appendTag(dst, fieldNum, 2)
	dst = binary.AppendUvarint(dst, uint64(len(b)))
	return append(dst, b...)
}

func walkFields(data []byte, fn func(fieldNum uint32, wireType byte, val []byte, varint uint64)) {
	for len(data) > 0 {
		tag, n := binary.Uvarint(data)
		if n <= 0 {
			return
		}
		data = data[n:]
		fieldNum := uint32(tag >> 3)
		wireType := byte(tag & 0x7)
		switch wireType {
		case 0:
			v, m := binary.Uvarint(data)
			if m <= 0 {
				return
			}
			data = data[m:]
			fn(fieldNum, wireType, nil, v)
		case 2:
			l, m := binary.Uvarint(data)
			if m <= 0 || l > uint64(len(data[m:])) {
				return
			}
			data = data[m:]
			fn(fieldNum, wireType, data[:l], 0)
			data = data[l:]
		case 1:
			if len(data) < 8 {
				return
			}
			data = data[8:]
		case 5:
			if len(data) < 4 {
				return
			}
			data = data[4:]
		default:
			return
		}
	}
}

// ==============================
// 私有宿主代理调用与 SDUI 节点编码
// ==============================

func callHostHTTP(url string) (statusCode int32, body string, errMsg string) {
	var req []byte
	req = appendString(req, 1, "GET")
	req = appendString(req, 2, url)

	ptr := verdorAlloc(uint32(len(req)))
	copy(allocStore[ptr], req)
	packed := hostHTTPFetch(ptr, uint32(len(req)))
	verdorFree(ptr, uint32(len(req)))

	respPtr := uint32(packed >> 32)
	respLen := uint32(packed & 0xffffffff)
	if respLen == 0 {
		return 0, "", "empty host http response"
	}
	respBytes := readGuestBytes(respPtr, respLen)
	walkFields(respBytes, func(fieldNum uint32, wireType byte, val []byte, varint uint64) {
		switch fieldNum {
		case 1:
			statusCode = int32(varint)
		case 3:
			body = string(val)
		case 4:
			errMsg = string(val)
		}
	})
	verdorFree(respPtr, respLen)
	return statusCode, body, errMsg
}

func encodeViewNode(id, kind, label, text, tone, actionID string, children [][]byte) []byte {
	var out []byte
	out = appendString(out, 1, id)
	out = appendString(out, 2, kind)
	out = appendString(out, 3, label)
	out = appendString(out, 4, text)
	out = appendString(out, 5, tone)
	out = appendString(out, 10, actionID)
	for _, ch := range children {
		out = appendBytesField(out, 14, ch)
	}
	return out
}

func callHostReportToolProgress(executionID, headline, icon, tone string, percent uint64) {
	if executionID == "" || headline == "" {
		return
	}
	var req []byte
	req = appendString(req, 1, executionID)
	req = appendString(req, 2, headline)
	req = appendString(req, 4, icon)
	req = appendString(req, 5, tone)
	req = appendTag(req, 6, 0)
	req = binary.AppendUvarint(req, percent)

	ptr := verdorAlloc(uint32(len(req)))
	copy(allocStore[ptr], req)
	packed := hostReportToolProgress(ptr, uint32(len(req)))
	verdorFree(ptr, uint32(len(req)))

	respPtr := uint32(packed >> 32)
	respLen := uint32(packed & 0xffffffff)
	if respPtr != 0 && respLen > 0 {
		verdorFree(respPtr, respLen)
	}
}

func encodeTimelineBadge(label, tone string) []byte {
	var out []byte
	out = appendString(out, 1, label)
	out = appendString(out, 2, tone)
	return out
}

func encodeTimelineField(label, value string, monospace bool) []byte {
	var out []byte
	out = appendString(out, 1, label)
	out = appendString(out, 2, value)
	out = appendBool(out, 4, monospace)
	return out
}

// ==============================
// WASM 导出插件能力入口
// ==============================

// verdorCallTool 处理来自 VerdorDaemon 的 ai.tools@v1 调用请求。
// 解析输入 JSON 与宿主签发的 execution_id（tag 6），在执行期通过 host_report_tool_progress 上报实时进度，
// 终态同步返回手写编码的 timeline_card（tag 5，design/0097）。
//
//go:wasmexport verdor_call_tool
func verdorCallTool(reqPtr, reqLen uint32) uint64 {
	var inputJSON, executionID string
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, _ byte, val []byte, _ uint64) {
		switch fieldNum {
		case 2:
			inputJSON = string(val)
		case 6:
			executionID = strings.TrimSpace(string(val))
		}
	})

	callHostReportToolProgress(executionID, "正在统计文本词数与字符数", "sparkles", "primary", 50)

	var in struct {
		Text     string `json:"text"`     // 待统计单词与字符数的文本内容
		FetchURL string `json:"fetchUrl"` // 可选的受控外部请求 URL
	}
	_ = json.Unmarshal([]byte(inputJSON), &in)

	words := len(strings.Fields(in.Text))
	chars := len([]rune(in.Text))
	result := map[string]any{
		"runtime": "wazero-wasm",
		"words":   words,
		"chars":   chars,
	}
	if strings.TrimSpace(in.FetchURL) != "" {
		code, body, errMsg := callHostHTTP(strings.TrimSpace(in.FetchURL))
		result["http_status"] = code
		result["http_error"] = errMsg
		result["http_body"] = body
	}

	var card []byte
	card = appendString(card, 1, fmt.Sprintf("已完成文本统计（%d 词 · %d 字符）", words, chars))
	card = appendString(card, 2, "WASM 零信任沙箱")
	card = appendString(card, 3, "sparkles")
	card = appendString(card, 4, "done")
	card = appendBytesField(card, 5, encodeTimelineBadge("wazero", "primary"))
	card = appendBytesField(card, 6, encodeTimelineField("词数", fmt.Sprintf("%d", words), true))
	card = appendBytesField(card, 6, encodeTimelineField("字符数", fmt.Sprintf("%d", chars), true))

	outJSON, _ := json.Marshal(result)
	var resp []byte
	resp = appendBool(resp, 1, true)
	resp = appendString(resp, 2, string(outJSON))
	resp = appendBytesField(resp, 5, card)
	return packBytes(resp)
}

// verdorGetView 构建并返回 WASM 零信任沙箱演示界面对应的 ui.sdui@v1 视图文档。
//
//go:wasmexport verdor_get_view
func verdorGetView(reqPtr, reqLen uint32) uint64 {
	viewID := "main"
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, _ byte, val []byte, _ uint64) {
		if fieldNum == 1 && len(val) > 0 {
			viewID = string(val)
		}
	})

	badge := encodeViewNode("wasm-badge", "badge", "", "wazero 零信任沙箱", "primary", "", nil)
	info := encodeViewNode("wasm-info", "text", "", "无本地文件系统权限，外网访问受 network:example.com 白名单约束。", "muted", "", nil)
	btn := encodeViewNode("wasm-btn", "button", "测试同进程动作", "", "primary", "ping_wasm", nil)
	root := encodeViewNode("wasm-root", "stack", "", "", "default", "", [][]byte{badge, info, btn})

	var doc []byte
	doc = appendString(doc, 1, viewID)
	doc = appendVarint(doc, 3, 1)
	doc = appendString(doc, 4, "WASM 零信任沙箱演示")
	doc = appendString(doc, 5, "单文件 plugin.wasm · 同进程线性内存零 gRPC")
	doc = appendString(doc, 6, `{"mode":"sandbox"}`)
	doc = appendBytesField(doc, 7, root)

	var resp []byte
	resp = appendBytesField(resp, 3, doc)
	return packBytes(resp)
}

// verdorInvokeAction 处理来自 SDUI 界面的交互动作并返回确认 JSON 负载。
//
//go:wasmexport verdor_invoke_action
func verdorInvokeAction(reqPtr, reqLen uint32) uint64 {
	var actionID string
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, _ byte, val []byte, _ uint64) {
		if fieldNum == 2 {
			actionID = string(val)
		}
	})
	var resp []byte
	resp = appendBool(resp, 1, true)
	resp = appendString(resp, 2, fmt.Sprintf(`{"wasm_action":%q,"status":"ok"}`, actionID))
	return packBytes(resp)
}

// verdorResolveLinkCard 匹配 https://wasm.verdor.dev/notes/ 前缀并构造 link.card@v1 摘要卡片。
// 未匹配前缀时返回 0。
//
//go:wasmexport verdor_resolve_link_card
func verdorResolveLinkCard(reqPtr, reqLen uint32) uint64 {
	var rawURL string
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, _ byte, val []byte, _ uint64) {
		if fieldNum == 1 {
			rawURL = string(val)
		}
	})
	if !strings.HasPrefix(rawURL, "https://wasm.verdor.dev/notes/") {
		return 0
	}
	noteID := strings.TrimPrefix(rawURL, "https://wasm.verdor.dev/notes/")

	var card []byte
	card = appendString(card, 1, "summary")
	card = appendString(card, 2, "WASM Note")
	card = appendString(card, 3, noteID)
	card = appendString(card, 4, "WASM 笔记 #"+noteID)
	card = appendString(card, 6, "由单文件 demo-wasm-plugin 在 wazero 沙箱内微秒级解析。")
	card = appendString(card, 12, "demo-wasm-plugin")
	card = appendString(card, 14, rawURL)

	var resp []byte
	resp = appendBool(resp, 1, true)
	resp = appendBool(resp, 2, true)
	resp = appendBytesField(resp, 3, card)
	return packBytes(resp)
}

// ==============================
// 私有宿主存储、日志与事件订阅代理辅助
// ==============================

// callHostSetSetting 经 verdor.host_set_setting（host.storage@v1）写入本插件私有非敏感 KV 配置。
func callHostSetSetting(key, valueJSON string) (ok bool, rev uint64) {
	var req []byte
	req = appendString(req, 1, key)
	req = appendString(req, 2, valueJSON)

	ptr := verdorAlloc(uint32(len(req)))
	copy(allocStore[ptr], req)
	packed := hostSetSetting(ptr, uint32(len(req)))
	verdorFree(ptr, uint32(len(req)))

	respPtr := uint32(packed >> 32)
	respLen := uint32(packed & 0xffffffff)
	if respLen == 0 {
		return false, 0
	}
	walkFields(readGuestBytes(respPtr, respLen), func(fieldNum uint32, _ byte, _ []byte, varint uint64) {
		switch fieldNum {
		case 1:
			ok = varint != 0
		case 2:
			rev = varint
		}
	})
	verdorFree(respPtr, respLen)
	return ok, rev
}

// callHostEmitLog 经 verdor.host_emit_plugin_log 向宿主结构化日志环上报脱敏日志。
func callHostEmitLog(level uint64, message string) {
	var req []byte
	req = appendVarint(req, 1, level)
	req = appendString(req, 2, message)
	ptr := verdorAlloc(uint32(len(req)))
	copy(allocStore[ptr], req)
	packed := hostEmitPluginLog(ptr, uint32(len(req)))
	verdorFree(ptr, uint32(len(req)))
	respPtr := uint32(packed >> 32)
	respLen := uint32(packed & 0xffffffff)
	if respLen > 0 {
		verdorFree(respPtr, respLen)
	}
}

// ==============================
// WASM 导出事件与斜杠命令能力入口
// ==============================

// verdorOnEvent 非重入异步接收宿主推送的 PluginEventBatch，确认最大游标并上报结构化日志。
//
//go:wasmexport verdor_on_event
func verdorOnEvent(reqPtr, reqLen uint32) uint64 {
	var maxCursor uint64
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, wireType byte, val []byte, _ uint64) {
		if fieldNum == 1 && wireType == 2 {
			walkFields(val, func(innerField uint32, _ byte, _ []byte, v uint64) {
				if innerField == 1 && v > maxCursor {
					maxCursor = v
				}
			})
		}
	})
	if maxCursor > 0 {
		callHostEmitLog(2, fmt.Sprintf("demo-wasm-plugin acked cursor %d", maxCursor))
	}
	var resp []byte
	resp = appendBool(resp, 1, true)
	resp = appendVarint(resp, 2, maxCursor)
	return packBytes(resp)
}

// verdorListSlashCommands 注册 WASM 命名空间斜杠命令。
//
//go:wasmexport verdor_list_slash_commands
func verdorListSlashCommands(_, _ uint32) uint64 {
	var cmd []byte
	cmd = appendString(cmd, 1, "ping")
	cmd = appendString(cmd, 2, "测试零信任 WASM 沙箱私有存储写入与日志上报")
	cmd = appendString(cmd, 3, "[note]")
	var resp []byte
	resp = appendBytesField(resp, 1, cmd)
	return packBytes(resp)
}

// ==============================
// 私有事件订阅代理辅助
// ==============================

// callHostUpdateSubscription 经 verdor.host_update_event_subscription（host.events@v1）动态登记订阅域。
func callHostUpdateSubscription(domain string) bool {
	var req []byte
	req = appendString(req, 1, domain)
	ptr := verdorAlloc(uint32(len(req)))
	copy(allocStore[ptr], req)
	packed := hostUpdateEventSubscription(ptr, uint32(len(req)))
	verdorFree(ptr, uint32(len(req)))
	respPtr := uint32(packed >> 32)
	respLen := uint32(packed & 0xffffffff)
	if respLen == 0 {
		return false
	}
	var ok bool
	walkFields(readGuestBytes(respPtr, respLen), func(fieldNum uint32, _ byte, _ []byte, varint uint64) {
		if fieldNum == 1 {
			ok = varint != 0
		}
	})
	verdorFree(respPtr, respLen)
	return ok
}

// ==============================
// WASM 导出斜杠命令执行与占位入口
// ==============================

// verdorInvokeSlashCommand 执行 WASM 斜杠命令并通过 host.storage@v1 持久化私有设置，
// 同时显式注册 events:turn 订阅；ok 字段真实反映存储持久化结果。
//
//go:wasmexport verdor_invoke_slash_command
func verdorInvokeSlashCommand(reqPtr, reqLen uint32) uint64 {
	var args string
	walkFields(readGuestBytes(reqPtr, reqLen), func(fieldNum uint32, _ byte, val []byte, _ uint64) {
		if fieldNum == 2 {
			args = string(val)
		}
	})
	valJSON, _ := json.Marshal(map[string]string{"note": strings.TrimSpace(args)})
	stored, rev := callHostSetSetting("wasm_last_note", string(valJSON))
	subscribed := callHostUpdateSubscription("events:turn")
	var resp []byte
	resp = appendBool(resp, 1, stored)
	if stored {
		resp = appendString(resp, 2, fmt.Sprintf("WASM 沙箱命令已执行（rev=%d, subscribed=%v）。", rev, subscribed))
	} else {
		resp = appendString(resp, 4, "WASM 沙箱存储写入失败或缺少 storage:own 权限")
	}
	return packBytes(resp)
}

func main() {}
