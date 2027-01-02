package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"reflect"
	"testing"
	"time"

	"golang.zx2c4.com/wireguard/conn"
)

func TestServerBindUsesStdNetOnWindowsOutsideLoopback(t *testing.T) {
	previous := hostOS
	defer func() { hostOS = previous }()
	stdNet := reflect.TypeOf(conn.NewStdNetBind())
	defaultBind := reflect.TypeOf(conn.NewDefaultBind())
	hostOS = "windows"
	if got := reflect.TypeOf(serverBind(false)); got != stdNet {
		t.Fatalf("windows server bind: got %v, want %v", got, stdNet)
	}
	if _, ok := serverBind(true).(*loopbackBind); !ok {
		t.Fatal("loopback server bind must stay on the loopback socket")
	}
	hostOS = "linux"
	if got := reflect.TypeOf(serverBind(false)); got != defaultBind {
		t.Fatalf("non-windows server bind: got %v, want %v", got, defaultBind)
	}
	if got := reflect.TypeOf(udpBind(false)); got != defaultBind {
		t.Fatalf("client bind changed: got %v, want %v", got, defaultBind)
	}
}

func TestRecipeBindOnlyListensOnLoopback(t *testing.T) {
	bind := udpBind(true).(*loopbackBind)
	_, _, err := bind.Open(0)
	if err != nil {
		t.Fatal(err)
	}
	defer bind.Close()
	address, err := netip.ParseAddrPort(bind.socket.LocalAddr().String())
	if err != nil || address.Addr() != netip.MustParseAddr("127.0.0.1") {
		t.Fatalf("unexpected local address: %v", bind.socket.LocalAddr())
	}
	peer, err := bind.ParseEndpoint("192.0.2.1:51820")
	if err != nil || bind.Send([][]byte{{1}}, peer) == nil {
		t.Fatal("recipe bind accepted a non-loopback destination")
	}
}

func TestBusinessRoutesAndHeaders(t *testing.T) {
	for _, method := range []string{"GET", "POST", "PUT", "PATCH", "DELETE"} {
		request := httptest.NewRequest(method, "http://localhost/v1/business/api/v1/projects?search=a", nil)
		if !businessRoute(request) {
			t.Fatalf("business route rejected: %s", method)
		}
	}
	for _, target := range []string{"/v1/business", "/v1/business-other/api", "/v1/workspace"} {
		if businessRoute(httptest.NewRequest("GET", "http://localhost"+target, nil)) {
			t.Fatalf("unrelated route accepted: %s", target)
		}
	}
	if businessRoute(httptest.NewRequest("TRACE", "http://localhost/v1/business/api/v1/projects", nil)) {
		t.Fatal("unsupported method accepted")
	}
	in := http.Header{"Content-Type": {"multipart/form-data; boundary=test"}, "Range": {"bytes=0-9"}, "Authorization": {"secret"}}
	out := http.Header{}
	copyBusinessHeaders(out, in)
	if out.Get("Content-Type") != "multipart/form-data; boundary=test" || out.Get("Range") != "bytes=0-9" || out.Get("Authorization") != "" {
		t.Fatalf("unexpected forwarded headers: %v", out)
	}
}

func TestPersonalFilesTransferRoutes(t *testing.T) {
	const download = "/v1/personal-files/content/0123456789abcdef0123456789abcdef"
	if personalFilesUploadLimit != 20*1024*1024*1024 {
		t.Fatalf("upload limit must follow the 20 GiB private-space quota, got %d", personalFilesUploadLimit)
	}
	for _, test := range []struct {
		method string
		path   string
		limit  int64
	}{
		{http.MethodGet, "/v1/personal-files?folder=example", 0},
		{http.MethodHead, download + "?version=example", 0},
		{http.MethodGet, download, 0},
		{http.MethodPut, "/v1/personal-files/content?name=example.txt", personalFilesUploadLimit},
		{http.MethodPost, "/v1/personal-files/command", 16384},
		{http.MethodDelete, download, -1},
		{http.MethodGet, "/v1/personal-files/content/invalid", -1},
		{http.MethodGet, "/v1/personal-files-extra", -1},
	} {
		request := httptest.NewRequest(test.method, "http://localhost"+test.path, nil)
		if got := transferBodyLimit(request); got != test.limit {
			t.Errorf("%s %s: got %d, want %d", test.method, test.path, got, test.limit)
		}
	}
}

func TestControlRequestsPassWhileDataConnectionsAreOccupied(t *testing.T) {
	release := make(chan struct{})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/v1/history" {
			w.WriteHeader(200)
			w.(http.Flusher).Flush()
			<-release
			return
		}
		io.WriteString(w, "ready")
	}))
	defer server.Close()
	defer close(release)
	data := &http.Transport{MaxConnsPerHost: 1}
	control := data.Clone()
	defer data.CloseIdleConnections()
	defer control.CloseIdleConnections()
	client := &http.Client{Transport: bridgeTransport{data, control}, Timeout: 2 * time.Second}
	held, err := client.Get(server.URL + "/v1/history")
	if err != nil {
		t.Fatal(err)
	}
	defer held.Body.Close()
	for _, path := range []string{"/v1/models", "/v1/status", "/v1/device", "/v1/cancel", "/v1/voice/cancel"} {
		response, err := client.Get(server.URL + path)
		if err != nil {
			t.Fatalf("control request blocked by the data stream: %s: %v", path, err)
		}
		body, err := io.ReadAll(response.Body)
		response.Body.Close()
		if err != nil || string(body) != "ready" {
			t.Fatalf("control response: %q: %v", body, err)
		}
	}
}

func TestConversationVisualRoutesRequireBoundedPost(t *testing.T) {
	for _, test := range []struct {
		method, path string
		want         int64
	}{
		{http.MethodPost, "/v1/conversation-diagrams", 256},
		{http.MethodPost, "/v1/conversation-images", 3 * 1024 * 1024},
		{http.MethodGet, "/v1/conversation-diagrams", 0},
		{http.MethodPost, "/v1/conversation-diagrams?size=full", 0},
		{http.MethodPost, "/v1/conversation-diagrams-extra", 0},
	} {
		request := httptest.NewRequest(test.method, test.path, nil)
		if got := conversationVisualBodyLimit(request); got != test.want {
			t.Errorf("%s %s: got %d, want %d", test.method, test.path, got, test.want)
		}
	}
}
