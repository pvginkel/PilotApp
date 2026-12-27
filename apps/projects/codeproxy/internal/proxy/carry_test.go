package proxy

import (
	"compress/gzip"
	"io"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/pvginkel/PilotApp/codeproxy/internal/fakeeditor"
)

const socketPath = "/code/" + one + "/" + fakeeditor.Version + "?reconnectionToken=example"

func TestAnEnvironmentsEditorAnswersUnderItsPath(t *testing.T) {
	s := newStage(t)
	s.run(one, "Example One", editorToken)
	page := s.ask("GET", "/code/"+one)
	if page.StatusCode != http.StatusOK || !strings.Contains(page.body, "Fake editor") {
		t.Fatalf("got %d %s", page.StatusCode, page.body)
	}
	script := s.ask("GET", "/code/"+one+"/"+fakeeditor.Version+"/static/workbench.js", "Sec-Fetch-Mode: no-cors")
	if script.StatusCode != http.StatusOK || script.Header.Get("Content-Type") != "text/javascript" {
		t.Errorf("the script: got %d %q", script.StatusCode, script.Header.Get("Content-Type"))
	}
	if missing := s.ask("GET", "/code/"+one+"/elsewhere"); missing.StatusCode != http.StatusNotFound ||
		!strings.Contains(missing.body, "404 page not found") {
		t.Errorf("the editor's own 404: got %d %s", missing.StatusCode, missing.body)
	}
}

func TestThePathAndTheQueryArriveByteForByte(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	encoded := "/code/%65xample-one-0a1b2%63"
	targets := []string{
		"/code/" + one,
		"/code/" + one + "/",
		"/code/" + one + "?",
		"/code/" + one + "?folder=/work/Example&tkn=&a=b;c&d=%zz&e+f=%2B&&",
		"/code/" + one + "/a%2Fb/%7Euser/~user/%e2%82%ac/%E2%82%AC",
		"/code/" + one + `/a"b/{c}|d^e/[f]/@:$&'()*+,;=!`,
		"/code/" + one + "/../" + two + "/./a//b/",
		encoded,
		encoded + "/a%20b?c%20d",
	}
	for _, target := range targets {
		s.ask("GET", target)
	}
	var arrived []string
	for _, arrival := range editor.Arrivals() {
		arrived = append(arrived, arrival.Target)
	}
	if !slices.Equal(arrived, targets) {
		t.Errorf("arrived\n%s\nwant\n%s", strings.Join(arrived, "\n"), strings.Join(targets, "\n"))
	}
}

func TestTheHeadersArriveAsSent(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	s.ask("GET", "/code/"+one,
		"Accept-Language: nl", "X-Example: a", "X-Example: b", "Origin: https://pilot.example.test",
		"Forwarded: host=front.example.test", "X-Forwarded-For: 192.0.2.7", "X-Forwarded-Host: front.example.test",
		"X-Forwarded-Proto: https")
	arrival := editor.Arrivals()[0]
	if arrival.Host != "pilot.example.test" {
		t.Errorf("Host %q", arrival.Host)
	}
	want := http.Header{
		"Accept-Language": {"nl"}, "X-Example": {"a", "b"}, "Origin": {"https://pilot.example.test"},
		"Forwarded": {"host=front.example.test"}, "X-Forwarded-For": {"192.0.2.7"},
		"X-Forwarded-Host": {"front.example.test"}, "X-Forwarded-Proto": {"https"}, "Sec-Fetch-Mode": {"navigate"},
	}
	if len(arrival.Header) != len(want) {
		t.Errorf("arrived %q, want %q", arrival.Header, want)
	}
	for name, values := range want {
		if !slices.Equal(arrival.Header[name], values) {
			t.Errorf("%s arrived %q, want %q", name, arrival.Header[name], values)
		}
	}
}

func TestATokenTheBrowserSendsIsDropped(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	for _, headers := range [][]string{
		{"X-Editor-Token: made-up"},
		{"x-editor-token: " + editorToken, "X-EDITOR-TOKEN: " + editorToken},
		{"X-Editor-Token: made-up", "Connection: close, X-Editor-Token"},
	} {
		if got := s.ask("GET", "/code/"+one, headers...); got.StatusCode != http.StatusOK {
			t.Errorf("%q: got %d", headers, got.StatusCode)
		}
	}
	s.reads("/environments/"+one, "/environments/"+one+"/editor/token")
}

func TestOnlyTheEditorsOwnCookiesGoOn(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	s.ask("GET", "/code/"+one,
		"Cookie: access_token=a; vscode-secret-key-path=/code/x; refresh_token=b;vscode-cli-secret-half=c=",
		"Cookie: id_token=d; not-vscode-e=f; vscode-g=h")
	s.ask("GET", "/code/"+one, "Cookie: access_token=a; refresh_token=b; id_token=d")
	dial(t, s, http.Header{"Cookie": {"access_token=a; vscode-g=h"}})
	want := []string{"vscode-secret-key-path=/code/x; vscode-cli-secret-half=c=; vscode-g=h", "", "vscode-g=h"}
	for i, arrival := range editor.Arrivals() {
		if got := strings.Join(arrival.Header["Cookie"], "\n"); got != want[i] {
			t.Errorf("the cookies that arrived: %q, want %q", got, want[i])
		}
	}
}

func TestEachEditorsCookiesArePinnedToItsPath(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	s.run(two, "", "example-token-of-two")
	for _, id := range []string{one, two} {
		cookies := s.ask("GET", "/code/"+id).Header.Values("Set-Cookie")
		if len(cookies) != 2 ||
			cookies[0] != "vscode-secret-key-path=/code/"+id+"/_vscode-cli/mint-key; SameSite=Strict; Path=/code/"+id ||
			!strings.HasSuffix(cookies[1], "; SameSite=Strict; HttpOnly; Max-Age=2592000; Path=/code/"+id) {
			t.Errorf("%s: got %q", id, cookies)
		}
	}
	_, opening := dial(t, s, nil)
	for _, cookie := range opening.Values("Set-Cookie") {
		if !strings.HasSuffix(cookie, "; Path=/code/"+one) || strings.Contains(cookie, "Path=/;") {
			t.Errorf("the WebSocket's opening set %q", cookie)
		}
	}
	if n := len(opening.Values("Set-Cookie")); n != 2 {
		t.Errorf("the WebSocket's opening set %d cookies", n)
	}
}

func TestEveryPathACookieIsSetOnIsReplaced(t *testing.T) {
	header := http.Header{"Set-Cookie": {
		"a=1", "b=2; Path=/", "c=3; path = /api ; Secure", "d=4;PATH=/a;Path=/b", "e=5; Path", "f=path; HttpOnly",
	}}
	pinCookies(header, "/code/x")
	want := []string{
		"a=1; Path=/code/x", "b=2; Path=/code/x", "c=3; Secure; Path=/code/x", "d=4; Path=/code/x",
		"e=5; Path=/code/x", "f=path; HttpOnly; Path=/code/x",
	}
	if !slices.Equal(header["Set-Cookie"], want) {
		t.Errorf("got %q, want %q", header["Set-Cookie"], want)
	}
}

func TestTheEditorsAnswerComesBackAsSent(t *testing.T) {
	s := newStage(t)
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Accept-Encoding") != "gzip" {
			t.Errorf("Accept-Encoding arrived %q", r.Header.Get("Accept-Encoding"))
		}
		w.Header().Add("Content-Security-Policy", "default-src 'self'")
		w.Header().Add("Content-Security-Policy", "frame-ancestors 'self'")
		w.Header().Set("X-Frame-Options", "SAMEORIGIN")
		w.Header().Set("Content-Encoding", "gzip")
		w.Header()["Content-Type"] = nil
		w.Header().Set("Date", "Tue, 22 Dec 2026 12:00:00 GMT")
		w.WriteHeader(http.StatusTeapot)
		body := gzip.NewWriter(w)
		_, _ = io.WriteString(body, "<html>compressed")
		_ = body.Close()
	}))
	got := s.ask("GET", "/code/"+one, "Accept-Encoding: gzip")
	if got.StatusCode != http.StatusTeapot {
		t.Errorf("got %d", got.StatusCode)
	}
	want := http.Header{
		"Content-Security-Policy": {"default-src 'self'", "frame-ancestors 'self'"}, "X-Frame-Options": {"SAMEORIGIN"},
		"Content-Encoding": {"gzip"}, "Date": {"Tue, 22 Dec 2026 12:00:00 GMT"},
	}
	got.Header.Del("Content-Length")
	for name := range got.Header {
		if !slices.Equal(got.Header[name], want[name]) {
			t.Errorf("%s came back %q, want %q", name, got.Header[name], want[name])
		}
	}
	if len(got.Header) != len(want) {
		t.Errorf("came back %q, want %q", got.Header, want)
	}
	plain, err := gzip.NewReader(strings.NewReader(got.body))
	if err != nil {
		t.Fatal(err)
	}
	if body, err := io.ReadAll(plain); err != nil || string(body) != "<html>compressed" {
		t.Errorf("the body came back %q, %v", body, err)
	}
}

func TestNoTypeIsMadeUpForAnAnswerWithNone(t *testing.T) {
	s := newStage(t)
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header()["Content-Type"] = nil
		_, _ = io.WriteString(w, "<html>an example")
	}))
	got := s.ask("GET", "/code/"+one)
	if kind, typed := got.Header["Content-Type"]; typed || got.body != "<html>an example" {
		t.Errorf("came back %q of type %q", got.body, kind)
	}
}

func TestVSCodesWaitWhileItDownloadsPasses(t *testing.T) {
	s := newStage(t)
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/html")
		w.WriteHeader(http.StatusAccepted)
		_, _ = io.WriteString(w, "The latest version is downloading")
	}))
	if got := s.ask("GET", "/code/"+one); got.StatusCode != http.StatusAccepted ||
		got.body != "The latest version is downloading" {
		t.Errorf("got %d %s", got.StatusCode, got.body)
	}
}

func TestAPathReachesTheEnvironmentItNamesAlone(t *testing.T) {
	s := newStage(t)
	first := s.run(one, "", editorToken)
	second := s.run(two, "", "example-token-of-two")
	s.ask("GET", "/code/"+one+"/../"+two+"/a")
	s.ask("GET", "/code/"+two+"?at=/code/"+one, "X-Forwarded-Host: "+one, "Referer: https://pilot.example.test/code/"+one)
	if got := first.Arrivals(); len(got) != 1 || got[0].Target != "/code/"+one+"/../"+two+"/a" {
		t.Errorf("the first editor got %+v", got)
	}
	if got := second.Arrivals(); len(got) != 1 || got[0].Target != "/code/"+two+"?at=/code/"+one {
		t.Errorf("the second editor got %+v", got)
	}
}

// dial opens a WebSocket of the first environment's editor through the proxy.
// The headers are those of the 101 that opened it.
func dial(t *testing.T, s *stage, header http.Header) (*websocket.Conn, http.Header) {
	t.Helper()
	//nolint:bodyclose // The answer of a WebSocket that opened has no body.
	socket, response, err := websocket.Dial(t.Context(), s.url+socketPath, &websocket.DialOptions{HTTPHeader: header})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = socket.CloseNow() })
	return socket, response.Header
}

func echoes(t *testing.T, socket *websocket.Conn, message string) {
	t.Helper()
	if err := socket.Write(t.Context(), websocket.MessageText, []byte(message)); err != nil {
		t.Fatal(err)
	}
	if _, got, err := socket.Read(t.Context()); err != nil || string(got) != message {
		t.Fatalf("got %q, %v, want %q", got, err, message)
	}
}

func TestAWebSocketIsHeldPastTheLimit(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 500 * time.Millisecond
	editor := s.run(one, "", editorToken)
	socket, _ := dial(t, s, nil)
	echoes(t, socket, "before")
	time.Sleep(2 * s.proxy.limit)
	echoes(t, socket, "after")
	if got := editor.Arrivals(); len(got) != 1 || got[0].Target != socketPath {
		t.Errorf("arrived %+v", got)
	}
}

func TestAWebSocketTheBrowserClosesEndsAtTheEditor(t *testing.T) {
	s := newStage(t)
	ended := make(chan struct{})
	editor := fakeeditor.New(editorToken)
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		editor.ServeHTTP(w, r)
		close(ended)
	}))
	socket, _ := dial(t, s, nil)
	echoes(t, socket, "hello")
	_ = socket.CloseNow()
	select {
	case <-ended:
	case <-time.After(5 * time.Second):
		t.Fatal("the editor still holds the WebSocket")
	}
}

func TestAnAnswerThatHasBegunIsNotTimed(t *testing.T) {
	s := newStage(t)
	s.proxy.limit = 500 * time.Millisecond
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		for range 4 {
			_, _ = io.WriteString(w, "part ")
			_ = http.NewResponseController(w).Flush()
			time.Sleep(s.proxy.limit / 2)
		}
	}))
	if got := s.ask("GET", "/code/"+one); got.StatusCode != http.StatusOK || got.body != "part part part part " {
		t.Errorf("got %d %q", got.StatusCode, got.body)
	}
}
