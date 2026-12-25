package proxy

import (
	"bytes"
	"encoding/pem"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

func TestWhatIsNoIDReachesNoRouteOfTheControllers(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	for segment, shown := range map[string]string{
		"..%2Fusage":            "../usage",
		"%2e%2e":                "..",
		"..":                    "..",
		one + "%2Feditor":       one + "/editor",
		one + "%2feditor%2f..":  one + "/editor/..",
		one + "%3Fwait=ready":   one + "?wait=ready",
		one + "%23":             one + "#",
		one + ";a=b":            one + ";a=b",
		one + "%0d%0aX:%20y":    one + "\r\nX: y",
		strings.ToUpper(one):    strings.ToUpper(one),
		"192.0.2.10:44558":      "192.0.2.10:44558",
		"%3Cb%3Ea%26b%22%3C/b>": "", // the segment ends at the slash
		strings.Repeat("a", 64): strings.Repeat("a", 64),
	} {
		got := s.ask("GET", "/code/"+segment+"/x")
		if shown == "" {
			shown = `&lt;b&gt;a&amp;b&#34;&lt;`
		}
		refused(t, got, http.StatusNotFound, fmt.Sprintf(absentLine, shown))
	}
	s.reads()
}

func TestAnIDTheFleetDoesNotHold(t *testing.T) {
	s := newStage(t)
	refused(t, s.ask("GET", "/code/"+two+"/a?b"), http.StatusNotFound, two+" is not in the fleet.")
	s.reads("/environments/" + two)
}

func TestADeletedEnvironmentIsNotInTheFleet(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "Example One", editorToken)
	s.ask("GET", "/code/"+one)
	editor.SetDown(true)
	s.controller.remove(one)
	refused(t, s.ask("GET", "/code/"+one), http.StatusNotFound, one+" is not in the fleet.")
}

func TestNothingElseIsUnderTheProxy(t *testing.T) {
	s := newStage(t)
	for _, target := range []string{"/", "/code", "/code/", "/code//" + one, "/code/?a", "/api/health", "/%63ode/" + one} {
		if got := s.ask("GET", target); got.StatusCode != http.StatusNotFound {
			t.Errorf("%s: got %d", target, got.StatusCode)
		}
	}
	s.reads()
}

func TestAnEditorThatDoesNotRunDoesNotAnswer(t *testing.T) {
	s := newStage(t)
	for _, state := range []string{"none", "starting", "failed"} {
		s.controller.place(one, placed{name: "Example One", state: state, token: editorToken})
		refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
		s.reads("/environments/" + one)
	}
	s.run(one, "Example One", editorToken)
	if got := s.ask("GET", "/code/"+one); got.StatusCode != http.StatusOK {
		t.Errorf("once it runs: got %d", got.StatusCode)
	}
}

func TestAnEditorWithNoTokenDoesNotAnswer(t *testing.T) {
	s := newStage(t)
	s.run(one, "Example One", "")
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
}

func TestTheIDStandsForAnEnvironmentWithNoName(t *testing.T) {
	s := newStage(t)
	s.controller.place(one, placed{state: "none"})
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, fmt.Sprintf(refusedLine, one))
}

func TestANameIsText(t *testing.T) {
	s := newStage(t)
	s.controller.place(one, placed{name: `<script>alert("1")</script> & more`, state: "none"})
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout,
		"VS Code in &lt;script&gt;alert(&#34;1&#34;)&lt;/script&gt; &amp; more does not answer.")
}

func TestAControllerThatRefusesIsAnEditorThatDoesNotAnswer(t *testing.T) {
	s := newStage(t)
	for name, instead := range map[string]func(w http.ResponseWriter){
		"another problem":        func(w http.ResponseWriter) { problem(w, http.StatusServiceUnavailable, "environment-unreadable") },
		"a 404 of no problem":    func(w http.ResponseWriter) { http.Error(w, `{"detail":"Not Found"}`, http.StatusNotFound) },
		"a 404 of another":       func(w http.ResponseWriter) { problem(w, http.StatusNotFound, "example") },
		"an answer not in JSON":  func(w http.ResponseWriter) { _, _ = io.WriteString(w, "<html>") },
		"the front door's error": func(w http.ResponseWriter) { http.Error(w, "<html>", http.StatusBadGateway) },
	} {
		s.controller.answering(func(w http.ResponseWriter, _ *http.Request) bool { instead(w); return true })
		t.Run(name, func(t *testing.T) {
			refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, fmt.Sprintf(refusedLine, one))
		})
	}
}

func TestTheTokensRefusalNamesTheEnvironment(t *testing.T) {
	s := newStage(t)
	s.run(one, "Example One", editorToken)
	s.controller.answering(func(w http.ResponseWriter, r *http.Request) bool {
		if !strings.HasSuffix(r.RequestURI, "/editor/token") {
			return false
		}
		problem(w, http.StatusBadGateway, "worker-unreachable")
		return true
	})
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
}

func TestARefusalGivesAPageToAPageLoadAlone(t *testing.T) {
	s := newStage(t)
	s.controller.place(one, placed{state: "none"})
	for target, status := range map[string]int{
		"/code/" + two: http.StatusNotFound,
		"/code/" + one: http.StatusGatewayTimeout,
	} {
		for _, asked := range []struct {
			headers []string
			page    bool
		}{
			{[]string{"Sec-Fetch-Mode: navigate", "Sec-Fetch-Dest: document"}, true},
			{[]string{"Sec-Fetch-Mode: navigate", "Sec-Fetch-Dest: iframe"}, true},
			{[]string{"Sec-Fetch-Mode: cors", "Accept: text/html"}, false},
			{[]string{"Sec-Fetch-Mode: no-cors", "Sec-Fetch-Dest: script"}, false},
			{[]string{"Sec-Fetch-Mode:", "Accept: text/html,application/xhtml+xml,*/*;q=0.8"}, true},
			{[]string{"Sec-Fetch-Mode:", "Accept: */*"}, false},
			{[]string{"Sec-Fetch-Mode: websocket", "Connection: Upgrade", "Upgrade: websocket"}, false},
			{[]string{"Sec-Fetch-Mode:", "Accept: text/html", "Connection: Upgrade", "Upgrade: websocket"}, false},
		} {
			got := s.ask("GET", target, asked.headers...)
			if got.StatusCode != status || (got.body != "") != asked.page {
				t.Errorf("%s %q: got %d %q", target, asked.headers, got.StatusCode, got.body)
			}
			if kept := got.Header.Get("Cache-Control"); kept != "no-store" {
				t.Errorf("%s %q: Cache-Control %q", target, asked.headers, kept)
			}
		}
	}
}

func TestARefusedWebSocketDoesNotOpen(t *testing.T) {
	s := newStage(t)
	_, response, err := websocket.Dial(t.Context(), s.url+socketPath, nil)
	if err == nil || response == nil {
		t.Fatalf("got %+v, %v", response, err)
	}
	defer func() { _ = response.Body.Close() }()
	if response.StatusCode != http.StatusNotFound {
		t.Errorf("got %d", response.StatusCode)
	}
}

func TestARefusedConnectionIsAnsweredAtOnce(t *testing.T) {
	s := newStage(t)
	listener, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	address := listener.Addr().String()
	_ = listener.Close()
	s.controller.place(one, placed{name: "Example One", state: "running", address: address, token: editorToken})
	began := time.Now()
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
	if took := time.Since(began); took > 2*time.Second {
		t.Errorf("answered after %s", took)
	}
	s.reads("/environments/"+one, "/environments/"+one+"/editor/token")
}

func TestTheGatesOwnAnswersStayBehindTheProxy(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "Example One", editorToken)
	editor.SetDown(true)
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
	if got := s.ask("HEAD", "/code/"+one); got.StatusCode != http.StatusGatewayTimeout {
		t.Errorf("HEAD of an editor that is down: got %d", got.StatusCode)
	}
	editor.SetDown(false)
	editor.SetToken("a token the controller does not give")
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
	if got := s.ask("HEAD", "/code/"+one); got.StatusCode != http.StatusGatewayTimeout {
		t.Errorf("HEAD of a gate that refuses: got %d", got.StatusCode)
	}
}

func TestOnlyTheGatesOwnProblemsAreHeldBack(t *testing.T) {
	s := newStage(t)
	body := `{"type":"example","detail":"` + strings.Repeat("long ", problemLimit/4) + `"}`
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/code/"+one+"/problem" {
			w.Header().Set("Content-Type", "application/problem+json")
		}
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = io.WriteString(w, body)
	}))
	for _, path := range []string{"/problem", "/plain"} {
		if got := s.ask("GET", "/code/"+one+path); got.StatusCode != http.StatusUnauthorized || got.body != body {
			t.Errorf("%s: got %d and %d bytes", path, got.StatusCode, len(got.body))
		}
	}
}

// within checks that ask was answered by the proxy's limit, and not before.
func within(t *testing.T, s *stage, ask func() answer) {
	t.Helper()
	began := time.Now()
	got := ask()
	if took := time.Since(began); took < s.proxy.limit || took > s.proxy.limit+time.Second {
		t.Errorf("answered after %s, the limit %s", took, s.proxy.limit)
	}
	if got.StatusCode != http.StatusGatewayTimeout {
		t.Errorf("got %d %s", got.StatusCode, got.body)
	}
}

// The tests below set a limit of their own; this one holds what ships.
func TestAnEditorHas10SecondsAndAConnectionToItUnderHalfOfThem(t *testing.T) {
	if limit := newStage(t).proxy.limit; limit != 10*time.Second {
		t.Errorf("an editor has %s to answer", limit)
	}
	// An address nobody is at then leaves time for the one that replaced it.
	if 2*dialLimit >= answerLimit {
		t.Errorf("a connection may take %s of the %s", dialLimit, answerLimit)
	}
}

func TestTheLimitCoversAnEditorThatNeverAnswers(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 300 * time.Millisecond
	s.runAt(one, "Example One", editorToken, http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		<-r.Context().Done()
	}))
	within(t, s, func() answer { return s.ask("GET", "/code/"+one) })
	within(t, s, func() answer {
		return s.ask("GET", socketPath, "Connection: Upgrade", "Upgrade: websocket", "Sec-Fetch-Mode: websocket")
	})
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in Example One does not answer.")
}

func TestTheLimitCoversTheControllersReadsAndASecondTry(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 500 * time.Millisecond
	editor := s.run(one, "", editorToken)
	s.ask("GET", "/code/"+one)
	editor.SetToken("another")
	s.controller.answering(func(http.ResponseWriter, *http.Request) bool {
		time.Sleep(300 * time.Millisecond)
		return false
	})
	within(t, s, func() answer { return s.ask("GET", "/code/"+one) })
}

func TestTheLimitHoldsWhileARequestWaitsForOthersReads(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 500 * time.Millisecond
	// A read that failed is shared with nobody, so that each request makes its
	// own, one at a time: 20 take 4 s.
	s.controller.answering(func(w http.ResponseWriter, _ *http.Request) bool {
		time.Sleep(200 * time.Millisecond)
		problem(w, http.StatusServiceUnavailable, "environment-unreadable")
		return true
	})
	began := time.Now()
	var all sync.WaitGroup
	for range 20 {
		all.Go(func() {
			refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in "+one+" does not answer.")
		})
	}
	all.Wait()
	if took := time.Since(began); took > s.proxy.limit+time.Second {
		t.Errorf("the last was answered after %s, the limit %s", took, s.proxy.limit)
	}
}

func TestTheLimitCoversABodyThatDoesNotArrive(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 300 * time.Millisecond
	s.run(one, "", editorToken)
	within(t, s, func() answer {
		return s.ask("POST", "/code/"+one, "Content-Length: 10", "Sec-Fetch-Mode: cors")
	})
}

func TestTheControllersCAIsTheOneGiven(t *testing.T) {
	controller := &fakeController{placed: map[string]placed{one: {name: "Example One", state: "none"}}}
	server := httptest.NewTLSServer(controller)
	t.Cleanup(server.Close)
	server.Config.ErrorLog = slog.NewLogLogger(slog.DiscardHandler, slog.LevelError)
	ca := filepath.Join(t.TempDir(), "ca.pem")
	certificate := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: server.Certificate().Raw})
	if err := os.WriteFile(ca, certificate, 0o600); err != nil {
		t.Fatal(err)
	}
	for file, shown := range map[string]string{ca: "Example One", "": one} {
		proxy, err := New(config.Config{
			ControllerURL: server.URL, ControllerToken: credential, ControllerCAFile: file, SignInOff: true,
		}, slog.New(slog.DiscardHandler))
		if err != nil {
			t.Fatal(err)
		}
		s := &stage{t: t, controller: controller, proxy: proxy, url: serving(t, proxy)}
		refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, fmt.Sprintf(refusedLine, shown))
	}
}

func TestACAFileThatHoldsNoCertificateStopsTheStart(t *testing.T) {
	empty := filepath.Join(t.TempDir(), "ca.pem")
	if err := os.WriteFile(empty, []byte("not PEM"), 0o600); err != nil {
		t.Fatal(err)
	}
	for _, file := range []string{empty, empty + ".absent"} {
		_, err := New(config.Config{ControllerURL: "https://controller.example.test", ControllerCAFile: file},
			slog.New(slog.DiscardHandler))
		if err == nil || !strings.Contains(err.Error(), file) {
			t.Errorf("%s: got %v", file, err)
		}
	}
}

func TestTheLogHoldsTheEnvironmentTheStatusAndTheTimeAlone(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "Example One", editorToken)
	secrets := []string{editorToken, "example-new-token", credential, "example-reconnection", "example-sign-in", "browsers-own"}
	ask := func() {
		s.ask("GET", "/code/"+one+"/file?reconnectionToken=example-reconnection",
			"Cookie: access_token=example-sign-in; vscode-a=example-sign-in", "X-Editor-Token: browsers-own")
	}
	ask()
	editor.SetToken("example-new-token")
	ask()
	editor.SetDown(true)
	ask()
	log := s.log.String()
	lines := strings.Split(strings.TrimSpace(log), "\n")
	if len(lines) != 3 {
		t.Fatalf("logged %s", log)
	}
	for i, status := range []string{"status=404", "status=504", "status=504"} {
		for _, part := range []string{"time=", "environment=" + one, status, "took="} {
			if !strings.Contains(lines[i], part) {
				t.Errorf("%s is not in %s", part, lines[i])
			}
		}
	}
	for _, secret := range secrets {
		if bytes.Contains([]byte(log), []byte(secret)) {
			t.Errorf("%q is in the log: %s", secret, log)
		}
	}
}
