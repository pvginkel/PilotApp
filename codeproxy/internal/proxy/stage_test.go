package proxy

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"sync"
	"testing"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
	"github.com/pvginkel/PilotApp/codeproxy/internal/fakeeditor"
)

const (
	credential  = "example-credential"
	one         = "example-one-0a1b2c"
	two         = "example-two-3d4e5f"
	editorToken = "example-token-of-one"
	keySecret   = "example-key-secret"
)

// placed is an environment as the controller holds it.
type placed struct {
	name    string
	state   string
	address string
	token   string
}

// fakeController plays the two routes of KubeCoder's controller that the
// proxy asks, as its docs/api/controller-api.md shapes them.
type fakeController struct {
	mu     sync.Mutex
	placed map[string]placed
	asked  []string
	// instead answers a request in the routes' place where it says true.
	instead func(w http.ResponseWriter, r *http.Request) bool
}

func (c *fakeController) place(id string, environment placed) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.placed[id] = environment
}

func (c *fakeController) remove(id string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	delete(c.placed, id)
}

func (c *fakeController) answering(instead func(w http.ResponseWriter, r *http.Request) bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.instead = instead
}

// reads is the routes asked since the last call, in order.
func (c *fakeController) reads() []string {
	c.mu.Lock()
	defer c.mu.Unlock()
	asked := c.asked
	c.asked = nil
	return asked
}

func (c *fakeController) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	c.mu.Lock()
	c.asked = append(c.asked, r.RequestURI)
	id, editorToken := strings.CutSuffix(strings.TrimPrefix(r.RequestURI, "/environments/"), "/editor/token")
	environment, held := c.placed[id]
	instead := c.instead
	c.mu.Unlock()
	switch {
	case instead != nil && instead(w, r):
	case r.Header.Get("Authorization") != "Bearer "+credential:
		problem(w, http.StatusUnauthorized, "unauthenticated")
	case !held:
		problem(w, http.StatusNotFound, "not-found")
	case !editorToken:
		editor := map[string]any{"state": environment.state, "address": nil, "basePath": "/code/" + id}
		if environment.state == "running" {
			editor["address"] = environment.address
		}
		answer := map[string]any{"envId": id, "name": nil, "capabilities": map[string]any{"editor": editor}}
		if environment.name != "" {
			answer["name"] = environment.name
		}
		_ = json.NewEncoder(w).Encode(answer)
	case environment.token == "":
		problem(w, http.StatusConflict, "capability-unavailable")
	default:
		_ = json.NewEncoder(w).Encode(map[string]string{"token": environment.token})
	}
}

func problem(w http.ResponseWriter, status int, kind string) {
	w.Header().Set("Content-Type", "application/problem+json")
	w.WriteHeader(status)
	_, _ = fmt.Fprintf(w, `{"type":%q,"title":"An example","status":%d}`, kind, status)
}

// logged is what the proxy logged, written from many goroutines.
type logged struct {
	mu   sync.Mutex
	text bytes.Buffer
}

func (l *logged) Write(p []byte) (int, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.text.Write(p)
}

func (l *logged) String() string {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.text.String()
}

// stage is a proxy at url beside a controller of its own.
type stage struct {
	t          *testing.T
	controller *fakeController
	proxy      *Proxy
	log        *logged
	url        string
}

// newStage is a stage that checks no sign-in, as the dev stack does.
func newStage(t *testing.T) *stage {
	t.Helper()
	controller := &fakeController{placed: map[string]placed{}}
	return newStageAt(t, controller, serving(t, controller))
}

func newStageAt(t *testing.T, controller *fakeController, controllerURL string) *stage {
	t.Helper()
	return newStageOf(t, controller, config.Config{ControllerURL: controllerURL, SignInOff: true})
}

func newStageOf(t *testing.T, controller *fakeController, cfg config.Config) *stage {
	t.Helper()
	log := &logged{}
	cfg.ControllerToken, cfg.KeySecret = credential, keySecret
	proxy, err := New(cfg, slog.New(slog.NewTextHandler(log, nil)))
	if err != nil {
		t.Fatal(err)
	}
	return &stage{t: t, controller: controller, proxy: proxy, log: log, url: serving(t, proxy)}
}

// serving is the URL handler is served at until the test ends.
func serving(t *testing.T, handler http.Handler) string {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(func() {
		server.CloseClientConnections()
		server.Close()
	})
	return server.URL
}

func addressOf(url string) string {
	return strings.TrimPrefix(url, "http://")
}

// run places a fake editor of its own as the running editor of id.
func (s *stage) run(id, name, token string) *fakeeditor.Editor {
	s.t.Helper()
	editor := fakeeditor.New(token)
	s.runAt(id, name, token, editor)
	return editor
}

func (s *stage) runAt(id, name, token string, editor http.Handler) {
	s.t.Helper()
	address := addressOf(serving(s.t, editor))
	s.controller.place(id, placed{name: name, state: "running", address: address, token: token})
}

// answer is an answer of the proxy's, read whole.
type answer struct {
	*http.Response
	body string
}

// ask sends the proxy a request with target exactly as given and the headers,
// each `Name: value`, a page load's by default.
func (s *stage) ask(method, target string, headers ...string) answer {
	s.t.Helper()
	return s.send(method, target, "", headers...)
}

func (s *stage) send(method, target, body string, headers ...string) answer {
	s.t.Helper()
	connection, err := (&net.Dialer{}).DialContext(s.t.Context(), "tcp", addressOf(s.url))
	if err != nil {
		s.t.Fatal(err)
	}
	defer func() { _ = connection.Close() }()
	if !slices.ContainsFunc(headers, func(h string) bool { return strings.HasPrefix(h, "Sec-Fetch-Mode:") }) {
		headers = append(headers, "Sec-Fetch-Mode: navigate")
	}
	if !slices.ContainsFunc(headers, func(h string) bool { return strings.HasPrefix(h, "Connection:") }) {
		headers = append(headers, "Connection: close")
	}
	if body != "" {
		headers = append(headers, fmt.Sprintf("Content-Length: %d", len(body)))
	}
	head := fmt.Sprintf("%s %s HTTP/1.1\r\nHost: pilot.example.test\r\n%s\r\n\r\n", method, target, strings.Join(headers, "\r\n"))
	go func() { _, _ = io.WriteString(connection, head+body) }()
	response, err := http.ReadResponse(bufio.NewReader(connection), &http.Request{Method: method})
	if err != nil {
		s.t.Fatalf("%s %s: %v", method, target, err)
	}
	defer func() { _ = response.Body.Close() }()
	read, err := io.ReadAll(response.Body)
	if err != nil {
		s.t.Fatalf("%s %s: %v", method, target, err)
	}
	return answer{response, string(read)}
}

// reads checks what the controller was asked since the last look.
func (s *stage) reads(want ...string) {
	s.t.Helper()
	if got := s.controller.reads(); !slices.Equal(got, want) {
		s.t.Errorf("the controller was asked %q, want %q", got, want)
	}
}

const (
	refusedLine = "VS Code in %s does not answer."
	absentLine  = "%s is not in the fleet."
)

// line is the page of a refusal's line, as the browser gets it.
func line(text string) string {
	return `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pilot</title>` +
		`<p style="font-family:system-ui;margin:40px">` + text + `</p>`
}

// refused checks that got is the proxy's own page of status and text.
func refused(t *testing.T, got answer, status int, text string) {
	t.Helper()
	if got.StatusCode != status || got.body != line(text) {
		t.Errorf("got %d %s, want %d %s", got.StatusCode, got.body, status, line(text))
	}
	if kind := got.Header.Get("Content-Type"); kind != "text/html; charset=utf-8" {
		t.Errorf("a page of type %q", kind)
	}
}
