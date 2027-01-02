// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Qwen Server contributors.
package main

import (
	"bufio"
	"context"
	"crypto/subtle"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/netip"
	"net/textproto"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// The browser exits through the existing WireGuard tunnel: the client-side
// forward proxy lives on an ephemeral loopback port for Chromium and always
// talks to the in-tunnel listener below. The server-side proxy is the only
// component that reaches the public Internet, using strict IPv4 filtering.
const (
	browserProxyAddress   = "10.77.0.1:8767"
	browserHealthPath     = "/kiara-browser-health"
	browserDialTimeout    = 20 * time.Second
	browserResolveTimeout = 10 * time.Second
	browserHeaderTimeout  = 30 * time.Second
	browserIdleTimeout    = 90 * time.Second
)

var (
	browserPeerPrefix = netip.MustParsePrefix("10.77.0.0/24")
	// Every range below is refused even though some are technically
	// "global unicast" in netip: documentation, benchmarking, CGNAT,
	// metadata/link-local and reserved space must never be proxied.
	browserBlockedPrefixes = []netip.Prefix{
		netip.MustParsePrefix("0.0.0.0/8"),
		netip.MustParsePrefix("10.0.0.0/8"),
		netip.MustParsePrefix("100.64.0.0/10"),
		netip.MustParsePrefix("127.0.0.0/8"),
		netip.MustParsePrefix("169.254.0.0/16"),
		netip.MustParsePrefix("172.16.0.0/12"),
		netip.MustParsePrefix("192.0.0.0/24"),
		netip.MustParsePrefix("192.0.2.0/24"),
		netip.MustParsePrefix("192.88.99.0/24"),
		netip.MustParsePrefix("192.168.0.0/16"),
		netip.MustParsePrefix("198.18.0.0/15"),
		netip.MustParsePrefix("198.51.100.0/24"),
		netip.MustParsePrefix("203.0.113.0/24"),
		netip.MustParsePrefix("224.0.0.0/4"),
		netip.MustParsePrefix("240.0.0.0/4"),
	}
	browserInternalSuffixes = []string{
		".localhost", ".local", ".localdomain", ".internal", ".intranet",
		".lan", ".home", ".home.arpa", ".corp", ".test", ".invalid",
		".example", ".onion",
	}
)

// browserPublicIPv4 is deliberately IPv4-only. IPv6 and IPv4-mapped IPv6
// addresses are refused so one address family cannot bypass the filter.
func browserPublicIPv4(addr netip.Addr) bool {
	if !addr.Is4() || addr.Is4In6() {
		return false
	}
	if addr.IsUnspecified() || addr.IsLoopback() || addr.IsPrivate() ||
		addr.IsLinkLocalUnicast() || addr.IsLinkLocalMulticast() ||
		addr.IsInterfaceLocalMulticast() || addr.IsMulticast() {
		return false
	}
	for _, prefix := range browserBlockedPrefixes {
		if prefix.Contains(addr) {
			return false
		}
	}
	return true
}

// browserHostName validates a bare host (no port, no brackets) and refuses
// obvious internal names and non-public literals.
func browserHostName(raw string) (string, error) {
	host := strings.TrimSuffix(strings.ToLower(strings.TrimSpace(raw)), ".")
	if host == "" || len(host) > 253 {
		return "", errors.New("nom invalide")
	}
	if addr, err := netip.ParseAddr(host); err == nil {
		if !browserPublicIPv4(addr) {
			return "", errors.New("adresse refusée")
		}
		return host, nil
	}
	if strings.ContainsAny(host, " /\\@[]:%") {
		return "", errors.New("nom invalide")
	}
	labels := strings.Split(host, ".")
	if len(labels) < 2 {
		return "", errors.New("nom interne refusé")
	}
	for _, label := range labels {
		if label == "" || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return "", errors.New("nom invalide")
		}
		for _, character := range label {
			if (character < 'a' || character > 'z') && (character < '0' || character > '9') && character != '-' {
				return "", errors.New("nom invalide")
			}
		}
	}
	// A numeric top-level label is never a public DNS name.
	if last := labels[len(labels)-1]; strings.Trim(last, "0123456789") == "" {
		return "", errors.New("nom invalide")
	}
	for _, suffix := range browserInternalSuffixes {
		if strings.HasSuffix(host, suffix) {
			return "", errors.New("nom interne refusé")
		}
	}
	return host, nil
}

// browserRequestTarget parses an authority and enforces the 80/443 policy.
func browserRequestTarget(authority string, defaultPort int) (string, int, error) {
	host, port := authority, defaultPort
	if parsedHost, parsedPort, err := net.SplitHostPort(authority); err == nil {
		number, err := strconv.Atoi(parsedPort)
		if err != nil {
			return "", 0, errors.New("port invalide")
		}
		host, port = parsedHost, number
	} else if strings.Contains(authority, ":") {
		return "", 0, errors.New("cible invalide")
	}
	if port != 80 && port != 443 {
		return "", 0, errors.New("port refusé")
	}
	validated, err := browserHostName(host)
	if err != nil {
		return "", 0, err
	}
	return validated, port, nil
}

func browserAuthHeader(token string) string {
	return "Basic " + base64.StdEncoding.EncodeToString([]byte("kiara:"+token))
}

// browserAuthorized compares the whole expected header in constant time.
func browserAuthorized(header, token string) bool {
	if token == "" {
		return true
	}
	expected := browserAuthHeader(token)
	return subtle.ConstantTimeCompare([]byte(header), []byte(expected)) == 1
}

func browserCleanHeaders(header http.Header) {
	for _, name := range []string{
		"Proxy-Authorization", "Proxy-Authenticate", "Proxy-Connection",
		"Connection", "Keep-Alive", "TE", "Trailer", "Transfer-Encoding",
		"Upgrade", "Expect",
		"X-Qwen-Bridge", "X-Qwen-Session", "X-Qwen-Request", "X-Fred-Agent-Protocol",
	} {
		header.Del(name)
	}
}

func browserCleanResponseHeaders(header http.Header) {
	for _, name := range []string{
		"Connection", "Keep-Alive", "Proxy-Authenticate", "Proxy-Connection",
		"TE", "Trailer", "Transfer-Encoding", "Upgrade",
	} {
		header.Del(name)
	}
}

func browserRelayResponse(w http.ResponseWriter, response *http.Response) {
	defer response.Body.Close()
	browserCleanResponseHeaders(response.Header)
	for name, values := range response.Header {
		for _, value := range values {
			w.Header().Add(name, value)
		}
	}
	w.WriteHeader(response.StatusCode)
	io.Copy(w, response.Body)
}

// browserRelay copies two streams until either side stops, then closes both so
// the remaining copy cannot hang.
func browserRelay(first net.Conn, firstReader io.Reader, second net.Conn, secondReader io.Reader) {
	done := make(chan struct{}, 2)
	go func() {
		io.Copy(second, firstReader)
		done <- struct{}{}
	}()
	go func() {
		io.Copy(first, secondReader)
		done <- struct{}{}
	}()
	<-done
	first.Close()
	second.Close()
	<-done
}

// browserReadConnectResponse consumes a proxy response header without losing
// any tunnel data already buffered after it.
func browserReadConnectResponse(reader *bufio.Reader) (int, error) {
	text := textproto.NewReader(reader)
	line, err := text.ReadLine()
	if err != nil {
		return 0, err
	}
	fields := strings.SplitN(line, " ", 3)
	if len(fields) < 2 {
		return 0, errors.New("réponse proxy invalide")
	}
	code, err := strconv.Atoi(fields[1])
	if err != nil || code < 100 || code > 599 {
		return 0, errors.New("réponse proxy invalide")
	}
	for {
		line, err := text.ReadLine()
		if err != nil {
			return 0, err
		}
		if line == "" {
			break
		}
	}
	return code, nil
}

func browserPeerAddress(remote string) bool {
	host, _, err := net.SplitHostPort(remote)
	if err != nil {
		return false
	}
	addr, err := netip.ParseAddr(host)
	if err != nil || !addr.Is4() || !browserPeerPrefix.Contains(addr) {
		return false
	}
	return addr != netip.MustParseAddr("10.77.0.1")
}

type browserServerProxy struct {
	token    string
	resolver *net.Resolver
	dial     func(ctx context.Context, address string) (net.Conn, error)
}

func newBrowserServerHandler(token string) http.Handler {
	return &browserServerProxy{token: token, resolver: net.DefaultResolver}
}

func serveBrowserServer(listener net.Listener, token string) {
	server := &http.Server{
		Handler:           newBrowserServerHandler(token),
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       browserIdleTimeout,
		MaxHeaderBytes:    32768,
		ErrorLog:          log.New(io.Discard, "", 0),
	}
	go func() { _ = server.Serve(listener) }()
}

func (p *browserServerProxy) resolve(ctx context.Context, host string) (netip.Addr, error) {
	if addr, err := netip.ParseAddr(host); err == nil {
		if browserPublicIPv4(addr) {
			return addr, nil
		}
		return netip.Addr{}, errors.New("adresse refusée")
	}
	resolver := p.resolver
	if resolver == nil {
		resolver = net.DefaultResolver
	}
	ctx, cancel := context.WithTimeout(ctx, browserResolveTimeout)
	defer cancel()
	addresses, err := resolver.LookupNetIP(ctx, "ip4", host)
	if err != nil {
		return netip.Addr{}, errors.New("résolution impossible")
	}
	for _, addr := range addresses {
		addr = addr.Unmap()
		if browserPublicIPv4(addr) {
			return addr, nil
		}
	}
	return netip.Addr{}, errors.New("adresse publique introuvable")
}

func (p *browserServerProxy) dialContext() func(context.Context, string) (net.Conn, error) {
	if p.dial != nil {
		return p.dial
	}
	return func(ctx context.Context, address string) (net.Conn, error) {
		dialer := &net.Dialer{Timeout: browserDialTimeout}
		return dialer.DialContext(ctx, "tcp", address)
	}
}

func (p *browserServerProxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if !browserPeerAddress(r.RemoteAddr) {
		http.Error(w, "Pairs WireGuard uniquement", http.StatusForbidden)
		return
	}
	if !browserAuthorized(r.Header.Get("Proxy-Authorization"), p.token) {
		w.Header().Set("Proxy-Authenticate", `Basic realm="Kiara Navigateur"`)
		http.Error(w, "Authentification du navigateur requise", http.StatusProxyAuthRequired)
		return
	}
	if r.Method == http.MethodGet && !r.URL.IsAbs() && r.URL.Path == browserHealthPath && r.URL.RawQuery == "" {
		w.WriteHeader(http.StatusNoContent)
		return
	}
	if r.Method == http.MethodConnect {
		p.connect(w, r)
		return
	}
	p.forward(w, r)
}

func (p *browserServerProxy) connect(w http.ResponseWriter, r *http.Request) {
	host, port, err := browserRequestTarget(r.Host, 443)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	addr, err := p.resolve(r.Context(), host)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	upstream, err := p.dialContext()(r.Context(), net.JoinHostPort(addr.String(), strconv.Itoa(port)))
	if err != nil {
		http.Error(w, "Sortie Internet indisponible", http.StatusBadGateway)
		return
	}
	hijacker, ok := w.(http.Hijacker)
	if !ok {
		upstream.Close()
		http.Error(w, "Tunnel non pris en charge", http.StatusInternalServerError)
		return
	}
	client, buffered, err := hijacker.Hijack()
	if err != nil {
		upstream.Close()
		return
	}
	if _, err := buffered.WriteString("HTTP/1.1 200 Connection Established\r\n\r\n"); err != nil {
		client.Close()
		upstream.Close()
		return
	}
	if err := buffered.Flush(); err != nil {
		client.Close()
		upstream.Close()
		return
	}
	browserRelay(client, buffered.Reader, upstream, bufio.NewReader(upstream))
}

func (p *browserServerProxy) forward(w http.ResponseWriter, r *http.Request) {
	target := r.Host
	if r.URL != nil && r.URL.IsAbs() {
		if !strings.EqualFold(r.URL.Scheme, "http") || r.URL.User != nil {
			http.Error(w, "Seul le proxy HTTP absolu est accepté", http.StatusBadRequest)
			return
		}
		target = r.URL.Host
	}
	if target == "" {
		http.Error(w, "Cible absente", http.StatusBadRequest)
		return
	}
	host, port, err := browserRequestTarget(target, 80)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	addr, err := p.resolve(r.Context(), host)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	upstream, err := p.dialContext()(r.Context(), net.JoinHostPort(addr.String(), strconv.Itoa(port)))
	if err != nil {
		http.Error(w, "Sortie Internet indisponible", http.StatusBadGateway)
		return
	}
	defer upstream.Close()

	out := r.Clone(r.Context())
	out.URL = &url.URL{
		Scheme:     "http",
		Host:       net.JoinHostPort(host, strconv.Itoa(port)),
		Path:       r.URL.Path,
		RawPath:    r.URL.RawPath,
		RawQuery:   r.URL.RawQuery,
		ForceQuery: r.URL.ForceQuery,
	}
	out.RequestURI = ""
	out.Host = target
	browserCleanHeaders(out.Header)
	out.Close = true

	if err := out.Write(upstream); err != nil {
		http.Error(w, "Sortie Internet interrompue", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Now().Add(browserHeaderTimeout))
	response, err := http.ReadResponse(bufio.NewReader(upstream), out)
	if err != nil {
		http.Error(w, "Réponse Internet invalide", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Time{})
	browserRelayResponse(w, response)
}

type browserClientProxy struct {
	token string
	dial  func(ctx context.Context) (net.Conn, error)
}

func listenBrowserClient(token string, dial func(context.Context) (net.Conn, error)) (net.Listener, int, error) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, 0, err
	}
	server := &http.Server{
		Handler:           &browserClientProxy{token: token, dial: dial},
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       browserIdleTimeout,
		MaxHeaderBytes:    32768,
		ErrorLog:          log.New(io.Discard, "", 0),
	}
	go func() { _ = server.Serve(listener) }()
	return listener, listener.Addr().(*net.TCPAddr).Port, nil
}

func (p *browserClientProxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if !browserAuthorized(r.Header.Get("Proxy-Authorization"), p.token) {
		w.Header().Set("Proxy-Authenticate", `Basic realm="Kiara Navigateur"`)
		http.Error(w, "Authentification du navigateur requise", http.StatusProxyAuthRequired)
		return
	}
	if r.Method == http.MethodGet && !r.URL.IsAbs() && r.URL.Path == browserHealthPath && r.URL.RawQuery == "" {
		p.health(w, r)
		return
	}
	if r.Method == http.MethodConnect {
		p.connect(w, r)
		return
	}
	p.forward(w, r)
}

func (p *browserClientProxy) health(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), browserDialTimeout)
	defer cancel()
	upstream, err := p.dial(ctx)
	if err != nil {
		http.Error(w, "Tunnel WireGuard indisponible", http.StatusServiceUnavailable)
		return
	}
	defer upstream.Close()
	fmt.Fprintf(upstream, "GET %s HTTP/1.1\r\nHost: %s\r\nProxy-Authorization: %s\r\nConnection: close\r\n\r\n",
		browserHealthPath, browserProxyAddress, browserAuthHeader(p.token))
	upstream.SetReadDeadline(time.Now().Add(browserHeaderTimeout))
	probe := &http.Request{Method: http.MethodGet, URL: &url.URL{Path: browserHealthPath}}
	response, err := http.ReadResponse(bufio.NewReader(upstream), probe)
	if err != nil {
		http.Error(w, "Réponse du proxy navigateur invalide", http.StatusBadGateway)
		return
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusNoContent {
		http.Error(w, "Proxy navigateur indisponible", http.StatusBadGateway)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func (p *browserClientProxy) connect(w http.ResponseWriter, r *http.Request) {
	host, port, err := browserRequestTarget(r.Host, 443)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	authority := net.JoinHostPort(host, strconv.Itoa(port))
	ctx, cancel := context.WithTimeout(r.Context(), browserDialTimeout)
	defer cancel()
	upstream, err := p.dial(ctx)
	if err != nil {
		http.Error(w, "Tunnel WireGuard indisponible", http.StatusServiceUnavailable)
		return
	}
	if _, err := fmt.Fprintf(upstream, "CONNECT %s HTTP/1.1\r\nHost: %s\r\nProxy-Authorization: %s\r\n\r\n",
		authority, authority, browserAuthHeader(p.token)); err != nil {
		upstream.Close()
		http.Error(w, "Tunnel WireGuard interrompu", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Now().Add(browserHeaderTimeout))
	reader := bufio.NewReader(upstream)
	code, err := browserReadConnectResponse(reader)
	if err != nil || code != http.StatusOK {
		upstream.Close()
		http.Error(w, "Tunnel navigateur refusé", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Time{})
	hijacker, ok := w.(http.Hijacker)
	if !ok {
		upstream.Close()
		http.Error(w, "Tunnel non pris en charge", http.StatusInternalServerError)
		return
	}
	client, buffered, err := hijacker.Hijack()
	if err != nil {
		upstream.Close()
		return
	}
	if _, err := buffered.WriteString("HTTP/1.1 200 Connection Established\r\n\r\n"); err != nil {
		client.Close()
		upstream.Close()
		return
	}
	if err := buffered.Flush(); err != nil {
		client.Close()
		upstream.Close()
		return
	}
	browserRelay(client, buffered.Reader, upstream, reader)
}

func (p *browserClientProxy) forward(w http.ResponseWriter, r *http.Request) {
	if r.URL == nil || !r.URL.IsAbs() || !strings.EqualFold(r.URL.Scheme, "http") || r.URL.User != nil {
		http.Error(w, "Seul le proxy HTTP absolu est accepté", http.StatusBadRequest)
		return
	}
	host, port, err := browserRequestTarget(r.URL.Host, 80)
	if err != nil {
		http.Error(w, "Cible refusée", http.StatusForbidden)
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), browserDialTimeout)
	defer cancel()
	upstream, err := p.dial(ctx)
	if err != nil {
		http.Error(w, "Tunnel WireGuard indisponible", http.StatusServiceUnavailable)
		return
	}
	defer upstream.Close()

	out := r.Clone(r.Context())
	out.URL = &url.URL{
		Scheme:     "http",
		Host:       net.JoinHostPort(host, strconv.Itoa(port)),
		Path:       r.URL.Path,
		RawPath:    r.URL.RawPath,
		RawQuery:   r.URL.RawQuery,
		ForceQuery: r.URL.ForceQuery,
	}
	out.RequestURI = ""
	out.Host = r.URL.Host
	browserCleanHeaders(out.Header)
	out.Header.Set("Proxy-Authorization", browserAuthHeader(p.token))
	out.Close = true

	if err := out.WriteProxy(upstream); err != nil {
		http.Error(w, "Tunnel WireGuard interrompu", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Now().Add(browserHeaderTimeout))
	response, err := http.ReadResponse(bufio.NewReader(upstream), out)
	if err != nil {
		http.Error(w, "Réponse du proxy navigateur invalide", http.StatusBadGateway)
		return
	}
	upstream.SetReadDeadline(time.Time{})
	browserRelayResponse(w, response)
}
