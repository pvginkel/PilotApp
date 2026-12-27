package proxy

import (
	"net/http"
	"net/http/httputil"
	"net/url"
	"slices"
	"strings"
)

// editorTokenHeader is the header KubeCoder's gate in front of an editor reads
// its token from.
const editorTokenHeader = "X-Editor-Token"

// editorCookiePrefix begins the name of every cookie of VS Code's.
const editorCookiePrefix = "vscode-"

// forwardingHeaders are what httputil.ReverseProxy takes off a request before
// its Rewrite runs. The gate passes them on, and VS Code builds its addresses
// from X-Forwarded-Host, or else Host.
var forwardingHeaders = []string{"Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto"}

// rewrite makes the request an editor gets of the browser's: the path and the
// query byte for byte, Host and every header as sent, but of the cookies the
// editor's own alone.
func rewrite(pr *httputil.ProxyRequest) {
	path, query, asked := strings.Cut(pr.In.RequestURI, "?")
	pr.Out.URL = &url.URL{Scheme: "http", Opaque: path, RawQuery: query, ForceQuery: asked}
	for _, name := range forwardingHeaders {
		if values, ok := pr.In.Header[name]; ok {
			pr.Out.Header[name] = values
		}
	}
	keepEditorCookies(pr.Out.Header)
}

// keepEditorCookies drops every cookie of a request's that is not VS Code's,
// Pilot's sign-in among them.
func keepEditorCookies(header http.Header) {
	var kept []string
	for _, line := range header.Values("Cookie") {
		for cookie := range strings.SplitSeq(line, ";") {
			if cookie = strings.TrimSpace(cookie); strings.HasPrefix(cookie, editorCookiePrefix) {
				kept = append(kept, cookie)
			}
		}
	}
	header.Del("Cookie")
	if kept != nil {
		header.Set("Cookie", strings.Join(kept, "; "))
	}
}

// pinCookies gives every cookie an answer sets the path alone, whatever path
// it was set on.
func pinCookies(header http.Header, path string) {
	cookies := header.Values("Set-Cookie")
	for i, cookie := range cookies {
		parts := strings.Split(cookie, ";")
		attributes := slices.DeleteFunc(parts[1:], func(attribute string) bool {
			name, _, _ := strings.Cut(attribute, "=")
			return strings.EqualFold(strings.TrimSpace(name), "path")
		})
		cookies[i] = strings.Join(append(parts[:1], attributes...), ";") + "; Path=" + path
	}
}
