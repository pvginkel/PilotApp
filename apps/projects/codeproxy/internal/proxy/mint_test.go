package proxy

import (
	"encoding/hex"
	"net/http"
	"net/http/cookiejar"
	"net/url"
	"strings"
	"testing"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

// mintOf is where VS Code's page asks for the key in the environment id,
// written out as VS Code 1.151.1 has it.
func mintOf(id string) string {
	return "/code/" + id + "/_vscode-cli/mint-key"
}

// browser keeps cookies as one does, for the stage's site.
type browser struct {
	s   *stage
	jar *cookiejar.Jar
}

func newBrowser(s *stage) *browser {
	s.t.Helper()
	jar, err := cookiejar.New(nil)
	if err != nil {
		s.t.Fatal(err)
	}
	return &browser{s: s, jar: jar}
}

func (b *browser) ask(method, target string, headers ...string) answer {
	b.s.t.Helper()
	at, err := url.Parse(site + target)
	if err != nil {
		b.s.t.Fatal(err)
	}
	var cookies []string
	for _, cookie := range b.jar.Cookies(at) {
		cookies = append(cookies, cookie.Name+"="+cookie.Value)
	}
	if cookies != nil {
		headers = append(headers, "Cookie: "+strings.Join(cookies, "; "))
	}
	got := b.s.ask(method, target, headers...)
	b.jar.SetCookies(at, got.Cookies())
	return got
}

// loads opens the editor of id and asks for the key as VS Code's page does:
// with a POST to the path its server named in a cookie the page reads.
func (b *browser) loads(id string) string {
	b.s.t.Helper()
	b.ask("GET", "/code/"+id)
	at, _ := url.Parse(site + "/code/" + id)
	var path string
	for _, cookie := range b.jar.Cookies(at) {
		if cookie.Name == "vscode-secret-key-path" {
			path = cookie.Value
		}
	}
	if path != mintOf(id) {
		b.s.t.Fatalf("the page asks for the key at %q", path)
	}
	got := b.ask("POST", path, "Sec-Fetch-Mode: cors", "Origin: "+site)
	if got.StatusCode != http.StatusOK || got.Header.Get("Content-Type") != "application/octet-stream" ||
		len(got.body) != 32 {
		b.s.t.Fatalf("the key: got %d, %d bytes of %q", got.StatusCode, len(got.body), got.Header.Get("Content-Type"))
	}
	return got.body
}

// half is the browser's half of the key, as the browser sends it.
func (b *browser) half() string {
	at, _ := url.Parse(site + "/code/" + one)
	for _, cookie := range b.jar.Cookies(at) {
		if cookie.Name == "editor-key-half" {
			return cookie.Value
		}
	}
	return ""
}

func TestABrowserHasOneKeyForEveryEnvironment(t *testing.T) {
	s := newStage(t)
	first := s.run(one, "", editorToken)
	second := s.run(two, "", "example-token-of-two")
	b := newBrowser(s)
	key := b.loads(one)
	half := b.half()
	if half == "" {
		t.Fatal("the browser got no half")
	}
	for _, id := range []string{one, two, one} {
		if b.loads(id) != key {
			t.Errorf("%s has another key", id)
		}
	}
	if b.half() != half {
		t.Error("the browser's half changed")
	}
	if other := newBrowser(s); other.loads(one) == key || other.half() == half {
		t.Error("another browser has the same key")
	}
	for _, arrival := range append(first.Arrivals(), second.Arrivals()...) {
		if arrival.Method != http.MethodGet || strings.Contains(arrival.Header.Get("Cookie"), "editor-key-half") {
			t.Errorf("an editor got %+v", arrival)
		}
	}
}

func TestTheKeyOutlivesTheProxyAndTheEnvironment(t *testing.T) {
	// HMAC-SHA256 of the half under keySecret.
	const half, key = "example-half", "30f3741ee5dfb6bbc5b17170dcac72b22324cf628a7ac9428c4a1f878caa81a2"
	for range 2 {
		s := newStage(t)
		got := s.ask("POST", mintOf(one), "Cookie: editor-key-half="+half)
		if hex.EncodeToString([]byte(got.body)) != key {
			t.Errorf("got %x, want %s: every browser loses its extensions' secrets", got.body, key)
		}
		s.reads()
	}
	s := newStage(t)
	s.proxy.minter = newMinter(config.Config{KeySecret: "another secret"})
	if got := s.ask("POST", mintOf(one), "Cookie: editor-key-half="+half); hex.EncodeToString([]byte(got.body)) == key {
		t.Error("another secret makes the same key")
	}
}

func TestEachRequestForTheKeyKeepsTheHalfFor400DaysMore(t *testing.T) {
	for address, secure := range map[string]string{site: "; Secure", "": "", "http://localhost:3500": ""} {
		s := newStageOf(t, &fakeController{}, config.Config{SignInOff: true, SiteURL: address})
		const attributes = "; Path=/code; Max-Age=34560000; HttpOnly"
		fresh := s.ask("POST", mintOf(one)).Header.Values("Set-Cookie")
		if len(fresh) != 1 || !strings.HasSuffix(fresh[0], attributes+secure+"; SameSite=Strict") ||
			len(strings.TrimPrefix(strings.Split(fresh[0], ";")[0], "editor-key-half=")) != 26 {
			t.Errorf("%q: a new half: %q", address, fresh)
		}
		got := s.ask("POST", mintOf(one), "Cookie: editor-key-half=example-half")
		if kept := got.Header.Values("Set-Cookie"); len(kept) != 1 ||
			kept[0] != "editor-key-half=example-half"+attributes+secure+"; SameSite=Strict" {
			t.Errorf("%q: a half the browser has: %q", address, kept)
		}
		if got.Header.Get("Cache-Control") != "no-store" {
			t.Errorf("%q: Cache-Control %q", address, got.Header.Get("Cache-Control"))
		}
	}
}

func TestAnEmptyHalfIsNone(t *testing.T) {
	s := newStage(t)
	first := s.ask("POST", mintOf(one), "Cookie: editor-key-half=")
	if second := s.ask("POST", mintOf(one), "Cookie: editor-key-half="); first.body == second.body {
		t.Error("two browsers have the same key")
	}
}

func TestOnlyAPostAsksForTheKey(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	for _, method := range []string{"GET", "HEAD", "PUT", "OPTIONS"} {
		got := s.ask(method, mintOf(one))
		if got.StatusCode != http.StatusMethodNotAllowed || got.body != "" || got.Header.Get("Allow") != "POST" ||
			got.Header.Values("Set-Cookie") != nil {
			t.Errorf("%s: got %d %q, %q", method, got.StatusCode, got.body, got.Header)
		}
	}
	if arrived := editor.Arrivals(); len(arrived) != 0 {
		t.Errorf("the editor got %+v", arrived)
	}
}

func TestTheKeyTakesASignIn(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	got := s.ask("POST", mintOf(one), "Sec-Fetch-Mode: cors", "Cookie: editor-key-half=example-half")
	if got.StatusCode != http.StatusUnauthorized || got.body != "" || got.Header.Values("Set-Cookie") != nil {
		t.Errorf("not signed in: got %d %q, setting %q", got.StatusCode, got.body, got.Header.Values("Set-Cookie"))
	}
	got = s.ask("POST", mintOf(one), "Sec-Fetch-Mode: cors", keycloak.signIn(t, nil)+"; editor-key-half=example-half")
	if got.StatusCode != http.StatusOK || len(got.body) != 32 {
		t.Errorf("signed in: got %d, %d bytes", got.StatusCode, len(got.body))
	}
}

func TestOtherPathsOfVSCodesGoToTheEditor(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	targets := []string{mintOf(one) + "/", mintOf(one) + "s", "/code/" + one + "/x/_vscode-cli/mint-key"}
	for _, target := range targets {
		s.ask("POST", target)
	}
	for i, arrival := range editor.Arrivals() {
		if arrival.Target != targets[i] {
			t.Errorf("arrived %q, want %q", arrival.Target, targets[i])
		}
	}
	for _, target := range []string{mintOf(one) + "?a=b", "/code/%65xample-one-0a1b2c/%5fvscode-cli/mint-key"} {
		if got := s.ask("POST", target); len(got.body) != 32 {
			t.Errorf("%s: got %d", target, got.StatusCode)
		}
	}
	if arrived := len(editor.Arrivals()); arrived != len(targets) {
		t.Errorf("the editor got %d requests", arrived)
	}
}
