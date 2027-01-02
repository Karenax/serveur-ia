// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Qwen Server contributors.
package main

import (
	"bufio"
	"context"
	"encoding/base64"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"
)

func TestBrowserPublicIPv4RefusesSpecialRanges(t *testing.T) {
	for _, address := range []string{"8.8.8.8", "1.1.1.1", "93.184.216.34", "203.0.114.1"} {
		if !browserPublicIPv4(netipAddr(t, address)) {
			t.Errorf("public address refused: %s", address)
		}
	}
	for _, address := range []string{
		"0.0.0.0", "10.0.0.1", "10.77.0.2", "100.64.0.1", "127.0.0.1", "169.254.169.254",
		"172.16.0.1", "192.0.0.1", "192.0.2.1", "192.88.99.1", "192.168.1.1",
		"198.18.0.1", "198.51.100.1", "203.0.113.1", "224.0.0.1", "240.0.0.1",
		"255.255.255.255", "::1", "2001:4860:4860::8888", "::ffff:8.8.8.8",
	} {
		if browserPublicIPv4(netipAddr(t, address)) {
			t.Errorf("special address accepted: %s", address)
		}
	}
}

func netipAddr(t *testing.T, value string) netip.Addr {
	t.Helper()
	address, err := netip.ParseAddr(value)
	if err != nil {
		t.Fatal(err)
	}
	return address
}

func TestBrowserHostNameRefusesInternalNames(t *testing.T) {
	for _, host := range []string{"example.com", "sub.example.com", "xn--bcher-kva.de", "93.184.216.34"} {
		if got, err := browserHostName(host); err != nil || got != host {
			t.Errorf("host refused: %s: %v", host, err)
		}
	}
	for _, host := range []string{
		"", "localhost", "example", "intranet.local", "service.internal", "a.test",
		"metadata.google.internal", "bad_host.com", "10.0.0.1", "169.254.169.254",
		"127.0.0.1", "::1", "example.123", "foo..example.com", "-bad.example.com",
	} {
		if _, err := browserHostName(host); err == nil {
			t.Errorf("internal host accepted: %s", host)
		}
	}
}

func TestBrowserRequestTargetEnforcesPorts(t *testing.T) {
	for _, test := range []struct {
		authority  string
		port       int
		wantHost   string
		wantPort   int
		wantFailed bool
	}{
		{"example.com", 80, "example.com", 80, false},
		{"example.com:443", 80, "example.com", 443, false},
		{"example.com:80", 443, "example.com", 80, false},
		{"example.com:8080", 80, "", 0, true},
		{"localhost:80", 80, "", 0, true},
		{"10.0.0.1:80", 80, "", 0, true},
		{"[2001:db8::1]:443", 443, "", 0, true},
		{"example.com:", 80, "", 0, true},
	} {
		host, port, err := browserRequestTarget(test.authority, test.port)
		if test.wantFailed {
			if err == nil {
				t.Errorf("%s: expected refusal", test.authority)
			}
			continue
		}
		if err != nil || host != test.wantHost || port != test.wantPort {
			t.Errorf("%s: got %s:%d (%v), want %s:%d", test.authority, host, port, err, test.wantHost, test.wantPort)
		}
	}
}

func TestBrowserHeadersAreStripped(t *testing.T) {
	header := http.Header{
		"Proxy-Authorization":   {"Basic secret"},
		"Connection":            {"keep-alive"},
		"Upgrade":               {"websocket"},
		"X-Qwen-Bridge":         {"secret"},
		"X-Fred-Agent-Protocol": {"secret"},
		"Accept":                {"text/html"},
	}
	browserCleanHeaders(header)
	for _, name := range []string{"Proxy-Authorization", "Connection", "Upgrade", "X-Qwen-Bridge", "X-Fred-Agent-Protocol"} {
		if header.Get(name) != "" {
			t.Errorf("sensitive header kept: %s", name)
		}
	}
	if header.Get("Accept") != "text/html" {
		t.Fatal("end-to-end header removed")
	}
}

func TestBrowserAuthorizationIsExact(t *testing.T) {
	token := "browser-secret"
	valid := "Basic " + base64.StdEncoding.EncodeToString([]byte("kiara:"+token))
	if !browserAuthorized(valid, token) {
		t.Fatal("valid credentials refused")
	}
	for _, header := range []string{"", "Basic ", valid + "x", "Bearer " + token} {
		if browserAuthorized(header, token) {
			t.Errorf("invalid credentials accepted: %q", header)
		}
	}
	if !browserAuthorized("", "") {
		t.Fatal("empty token must rely on the tunnel only")
	}
}

func TestBrowserServerRequiresPeerAndCredentials(t *testing.T) {
	proxy := &browserServerProxy{token: "browser-secret"}
	request := httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	request.RemoteAddr = "192.168.1.10:4444"
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusForbidden {
		t.Fatalf("non-peer accepted: %d", recorder.Code)
	}

	request = httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	request.RemoteAddr = "10.77.0.2:4444"
	recorder = httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusProxyAuthRequired || recorder.Header().Get("Proxy-Authenticate") == "" {
		t.Fatalf("missing challenge: %d %v", recorder.Code, recorder.Header())
	}
}

func TestBrowserServerHealthReturnsNoContent(t *testing.T) {
	proxy := &browserServerProxy{token: "browser-secret", dial: func(context.Context, string) (net.Conn, error) {
		t.Fatal("health must not dial the Internet")
		return nil, nil
	}}
	request := httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	request.RemoteAddr = "10.77.0.2:4444"
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusNoContent {
		t.Fatalf("health status: %d", recorder.Code)
	}
}

func TestBrowserServerForwardPinsValidatedAddress(t *testing.T) {
	clientEnd, originEnd := net.Pipe()
	defer originEnd.Close()
	dialed := make(chan string, 1)
	proxy := &browserServerProxy{
		token: "browser-secret",
		dial: func(ctx context.Context, address string) (net.Conn, error) {
			dialed <- address
			return clientEnd, nil
		},
	}
	seen := make(chan string, 1)
	go func() {
		reader := bufio.NewReader(originEnd)
		request, err := http.ReadRequest(reader)
		if err != nil {
			return
		}
		body, _ := io.ReadAll(request.Body)
		seen <- request.Method + " " + request.URL.RequestURI() + "|" +
			request.Header.Get("Proxy-Authorization") + "|" +
			request.Header.Get("X-Qwen-Bridge") + "|" + string(body)
		io.WriteString(originEnd, "HTTP/1.1 302 Found\r\nLocation: http://replacement.invalid/\r\nContent-Length: 0\r\n\r\n")
	}()

	request := httptest.NewRequest(http.MethodPost, "http://93.184.216.34/upload?q=1", strings.NewReader("payload"))
	request.RemoteAddr = "10.77.0.2:4444"
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	request.Header.Set("X-Qwen-Bridge", "bridge-secret")
	request.Header.Set("Connection", "keep-alive")
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)

	if recorder.Code != http.StatusFound {
		t.Fatalf("redirect must be relayed, not followed: %d", recorder.Code)
	}
	if location := recorder.Header().Get("Location"); location != "http://replacement.invalid/" {
		t.Fatalf("unexpected location: %q", location)
	}
	if address := <-dialed; address != "93.184.216.34:80" {
		t.Fatalf("dial must use the validated address, got %q", address)
	}
	if got := <-seen; got != "POST /upload?q=1|||payload" {
		t.Fatalf("unexpected original request: %q", got)
	}
	if recorder.Body.String() != "" {
		t.Fatalf("unexpected body: %q", recorder.Body.String())
	}
}

func TestBrowserServerRefusesPrivateTargetWithoutDial(t *testing.T) {
	proxy := &browserServerProxy{token: "", dial: func(context.Context, string) (net.Conn, error) {
		t.Fatal("private target must be refused before dialing")
		return nil, nil
	}}
	request := httptest.NewRequest(http.MethodGet, "http://10.0.0.5/", nil)
	request.RemoteAddr = "10.77.0.2:4444"
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusForbidden {
		t.Fatalf("private target accepted: %d", recorder.Code)
	}
}

func TestBrowserClientRequiresCredentials(t *testing.T) {
	proxy := &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		t.Fatal("unauthenticated request must not reach the tunnel")
		return nil, nil
	}}
	request := httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusProxyAuthRequired || recorder.Header().Get("Proxy-Authenticate") == "" {
		t.Fatalf("missing challenge: %d", recorder.Code)
	}
}

func TestBrowserClientHealthRequiresRemoteSuccess(t *testing.T) {
	clientEnd, serverEnd := net.Pipe()
	defer serverEnd.Close()
	proxy := &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		return clientEnd, nil
	}}
	go func() {
		request, err := http.ReadRequest(bufio.NewReader(serverEnd))
		if err != nil {
			return
		}
		if request.URL.Path != browserHealthPath || request.Header.Get("Proxy-Authorization") != browserAuthHeader("browser-secret") {
			io.WriteString(serverEnd, "HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
			return
		}
		io.WriteString(serverEnd, "HTTP/1.1 204 No Content\r\n\r\n")
	}()
	request := httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusNoContent {
		t.Fatalf("health must relay the remote 204, got %d", recorder.Code)
	}
}

func TestBrowserClientHealthMapsFailures(t *testing.T) {
	proxy := &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		return nil, io.ErrClosedPipe
	}}
	request := httptest.NewRequest(http.MethodGet, browserHealthPath, nil)
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusServiceUnavailable {
		t.Fatalf("tunnel failure must map to 503, got %d", recorder.Code)
	}

	clientEnd, serverEnd := net.Pipe()
	defer serverEnd.Close()
	go func() {
		http.ReadRequest(bufio.NewReader(serverEnd))
		io.WriteString(serverEnd, "HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
	}()
	proxy = &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		return clientEnd, nil
	}}
	recorder = httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusBadGateway {
		t.Fatalf("remote failure must map to 502, got %d", recorder.Code)
	}
}

func TestBrowserClientForwardUsesTunnelProxyRequest(t *testing.T) {
	clientEnd, serverEnd := net.Pipe()
	defer serverEnd.Close()
	proxy := &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		return clientEnd, nil
	}}
	seen := make(chan string, 1)
	go func() {
		request, err := http.ReadRequest(bufio.NewReader(serverEnd))
		if err != nil {
			return
		}
		seen <- request.Method + " " + request.URL.String() + "|" + request.Header.Get("Proxy-Authorization")
		io.WriteString(serverEnd, "HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
	}()
	request := httptest.NewRequest(http.MethodGet, "http://example.com/page", nil)
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusOK || recorder.Body.String() != "ok" {
		t.Fatalf("forward failed: %d %q", recorder.Code, recorder.Body.String())
	}
	if got := <-seen; got != "GET http://example.com/page|"+browserAuthHeader("browser-secret") {
		t.Fatalf("unexpected proxy request: %q", got)
	}
}

func TestBrowserClientRefusesNonProxyRequests(t *testing.T) {
	proxy := &browserClientProxy{token: "browser-secret", dial: func(context.Context) (net.Conn, error) {
		t.Fatal("draft request must be refused")
		return nil, nil
	}}
	request := httptest.NewRequest(http.MethodGet, "/elsewhere", nil)
	request.Header.Set("Proxy-Authorization", browserAuthHeader("browser-secret"))
	recorder := httptest.NewRecorder()
	proxy.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusBadRequest {
		t.Fatalf("unexpected status: %d", recorder.Code)
	}
}
