package fakeeditor

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"

	"github.com/coder/websocket"
)

const token = "example-token"

func start(t *testing.T) (*Editor, string) {
	t.Helper()
	editor := New(token)
	server := httptest.NewServer(editor)
	t.Cleanup(server.Close)
	return editor, server.URL
}

// answer is an answer of the fake editor's, read whole.
type answer struct {
	status int
	header http.Header
	body   string
}

func get(t *testing.T, url string, tokens ...string) answer {
	t.Helper()
	request, err := http.NewRequestWithContext(t.Context(), http.MethodGet, url, nil)
	if err != nil {
		t.Fatal(err)
	}
	request.Header["X-Editor-Token"] = tokens
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = response.Body.Close() }()
	body, err := io.ReadAll(response.Body)
	if err != nil {
		t.Fatal(err)
	}
	return answer{response.StatusCode, response.Header, string(body)}
}

func TestTheGateAdmitsItsOwnTokenOnce(t *testing.T) {
	editor, url := start(t)
	for _, tokens := range [][]string{nil, {""}, {"another"}, {token, token}} {
		got := get(t, url+"/code/example-env-1", tokens...)
		if got.status != http.StatusUnauthorized ||
			got.header.Get("Content-Type") != "application/problem+json" ||
			!strings.Contains(got.body, `"type":"editor-token-refused"`) {
			t.Errorf("%q: got %d %s", tokens, got.status, got.body)
		}
	}
	if got := get(t, url+"/code/example-env-1", token); got.status != http.StatusOK {
		t.Errorf("its own: got %d", got.status)
	}
	editor.SetToken("another")
	if got := get(t, url+"/code/example-env-1", token); got.status != http.StatusUnauthorized {
		t.Errorf("the one before: got %d", got.status)
	}
}

func TestTheGateAnswersForAnEditorThatIsDown(t *testing.T) {
	editor, url := start(t)
	editor.SetDown(true)
	got := get(t, url+"/code/example-env-1", token)
	if got.status != http.StatusBadGateway || !strings.Contains(got.body, `"type":"editor-unreachable"`) {
		t.Fatalf("got %d %s", got.status, got.body)
	}
}

func TestThePageAndItsScriptAreUnderTheBasePath(t *testing.T) {
	_, url := start(t)
	page := get(t, url+"/code/example-env-1", token)
	script := "/code/example-env-1/" + Version + "/static/workbench.js"
	if !strings.Contains(page.body, `src="`+script+`"`) {
		t.Fatalf("the page asks for no %s:\n%s", script, page.body)
	}
	if policies := page.header.Values("Content-Security-Policy"); !slices.Contains(policies, "frame-ancestors 'self'") {
		t.Errorf("policies %q", policies)
	}
	if got := get(t, url+script, token); got.status != http.StatusOK {
		t.Errorf("the script: got %d", got.status)
	}
	if got := get(t, url+"/elsewhere", token); got.status != http.StatusNotFound {
		t.Errorf("elsewhere: got %d", got.status)
	}
}

func TestVSCodesCookiesAreOnTheRoot(t *testing.T) {
	_, url := start(t)
	got := get(t, url+"/code/example-env-1", token)
	cookies := got.header.Values("Set-Cookie")
	if len(cookies) != 2 ||
		cookies[0] != "vscode-secret-key-path=/code/example-env-1/_vscode-cli/mint-key; SameSite=Strict; Path=/" ||
		!strings.HasPrefix(cookies[1], "vscode-cli-secret-half=") ||
		!strings.HasSuffix(cookies[1], "=; SameSite=Strict; HttpOnly; Max-Age=2592000; Path=/") {
		t.Fatalf("got %q", cookies)
	}
}

func TestTheWebSocketEchoes(t *testing.T) {
	_, url := start(t)
	//nolint:bodyclose // The answer of a WebSocket that opened has no body.
	socket, _, err := websocket.Dial(t.Context(), url+"/code/example-env-1/"+Version+"?reconnectionToken=a",
		&websocket.DialOptions{HTTPHeader: http.Header{"X-Editor-Token": {token}}})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = socket.CloseNow() }()
	if err := socket.Write(t.Context(), websocket.MessageText, []byte("hello")); err != nil {
		t.Fatal(err)
	}
	if _, message, err := socket.Read(t.Context()); err != nil || string(message) != "hello" {
		t.Fatalf("got %q, %v", message, err)
	}
}

func TestArrivalsAreReadOutsideTheGate(t *testing.T) {
	_, url := start(t)
	get(t, url+"/code/example-env-1/a%2Fb?c=%zz", token)
	get(t, url+"/code/example-env-1")
	body := get(t, url+ArrivalsPath).body
	var arrivals []Arrival
	if err := json.Unmarshal([]byte(body), &arrivals); err != nil {
		t.Fatal(err)
	}
	if len(arrivals) != 2 || arrivals[0].Target != "/code/example-env-1/a%2Fb?c=%zz" ||
		!arrivals[0].Admitted || arrivals[1].Admitted {
		t.Fatalf("got %+v", arrivals)
	}
	if strings.Contains(body, token) {
		t.Errorf("the arrivals give the token away: %s", body)
	}
}

func TestTheNewestArrivalsAreKept(t *testing.T) {
	editor := New(token)
	for range arrivalsKept + 1 {
		editor.ServeHTTP(httptest.NewRecorder(), httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/code/a-1", nil))
	}
	editor.ServeHTTP(httptest.NewRecorder(), httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/code/a-2", nil))
	arrivals := editor.Arrivals()
	if len(arrivals) != arrivalsKept || arrivals[len(arrivals)-1].Target != "/code/a-2" {
		t.Fatalf("got %d, the last %+v", len(arrivals), arrivals[len(arrivals)-1])
	}
}
