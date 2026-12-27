// Package fakeeditor stands in for what answers at the address the controller
// gives of an environment's editor: KubeCoder's gate, and behind it an editor
// with invented pages, VS Code's cookies and a WebSocket under its base path.
// One stands in for any number of environments, each under /code/<its id>.
package fakeeditor

import (
	"bytes"
	"crypto/rand"
	_ "embed"
	"encoding/base64"
	"encoding/json"
	"html/template"
	"net/http"
	"strings"
	"sync"

	"github.com/coder/websocket"
)

// Version is the segment VS Code's files and its WebSockets are under, after
// the base path; the commit is invented.
const Version = "stable-0123456789abcdef0123456789abcdef01234567"

// ArrivalsPath answers with the requests that arrived, in JSON. It is outside
// the gate, for a test to read at the fake editor's own address.
const ArrivalsPath = "/fake/arrivals"

// arrivalsKept is how many arrivals are kept, the newest.
const arrivalsKept = 1000

const tokenHeader = "X-Editor-Token"

var (
	//go:embed page.html
	pageSource string
	page       = template.Must(template.New("page").Parse(pageSource))
	//go:embed workbench.js
	workbench []byte
)

// Arrival is a request as it arrived at the gate.
type Arrival struct {
	Method string `json:"method"`
	// Target is the path and the query, as the request line had them.
	Target string `json:"target"`
	Host   string `json:"host"`
	// Header is every header but the gate's token.
	Header http.Header `json:"header"`
	// Admitted says whether the gate let it through to the editor.
	Admitted bool `json:"admitted"`
}

// Editor is the fake editor and its gate, a handler.
type Editor struct {
	mu       sync.Mutex
	token    string
	down     bool
	arrivals []Arrival
}

// New is a fake editor whose gate admits token.
func New(token string) *Editor {
	return &Editor{token: token}
}

// SetToken has the gate admit token and no other, as after a Reset.
func (e *Editor) SetToken(token string) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.token = token
}

// SetDown says whether the editor behind the gate is down, which the gate
// then answers for, as while VS Code starts.
func (e *Editor) SetDown(down bool) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.down = down
}

// Arrivals is the requests that arrived, the oldest first.
func (e *Editor) Arrivals() []Arrival {
	e.mu.Lock()
	defer e.mu.Unlock()
	return append([]Arrival{}, e.arrivals...)
}

func (e *Editor) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path == ArrivalsPath {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(e.Arrivals())
		return
	}
	admitted, down := e.arrived(r)
	switch {
	case !admitted:
		problem(w, http.StatusUnauthorized, "editor-token-refused")
	case down:
		problem(w, http.StatusBadGateway, "editor-unreachable")
	default:
		serve(w, r)
	}
}

// arrived notes r, and says whether the gate admits it, which takes exactly
// one token, its own, and whether the editor is down.
func (e *Editor) arrived(r *http.Request) (admitted, down bool) {
	e.mu.Lock()
	defer e.mu.Unlock()
	tokens := r.Header.Values(tokenHeader)
	admitted = len(tokens) == 1 && tokens[0] == e.token
	header := r.Header.Clone()
	header.Del(tokenHeader)
	e.arrivals = append(e.arrivals, Arrival{
		Method: r.Method, Target: r.RequestURI, Host: r.Host, Header: header, Admitted: admitted,
	})
	e.arrivals = e.arrivals[max(0, len(e.arrivals)-arrivalsKept):]
	return admitted, e.down
}

func problem(w http.ResponseWriter, status int, kind string) {
	w.Header().Set("Content-Type", "application/problem+json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"type": kind, "title": "The fake gate's answer", "status": status})
}

// serve is the editor's own answer, past the gate.
func serve(w http.ResponseWriter, r *http.Request) {
	rest, under := strings.CutPrefix(r.URL.Path, "/code/")
	environment, file, _ := strings.Cut(rest, "/")
	if !under || environment == "" {
		http.NotFound(w, r)
		return
	}
	base := "/code/" + environment
	setCookies(w, r, base)
	switch file {
	case "":
		servePage(w, environment, base)
	case Version:
		echo(w, r)
	case Version + "/static/workbench.js":
		w.Header().Set("Content-Type", "text/javascript")
		_, _ = w.Write(workbench)
	default:
		http.NotFound(w, r)
	}
}

// setCookies sets VS Code's two cookies on an answer, every one's, on / as VS
// Code does: where its page asks for the key of its extensions' secrets, and
// the browser's half of that key, kept once the browser has one.
func setCookies(w http.ResponseWriter, r *http.Request, base string) {
	var half string
	if cookie, err := r.Cookie("vscode-cli-secret-half"); err == nil {
		half = cookie.Value
	} else {
		secret := make([]byte, 32)
		_, _ = rand.Read(secret)
		half = base64.URLEncoding.EncodeToString(secret)
	}
	w.Header().Add("Set-Cookie", "vscode-secret-key-path="+base+"/_vscode-cli/mint-key; SameSite=Strict; Path=/")
	w.Header().Add("Set-Cookie", "vscode-cli-secret-half="+half+"; SameSite=Strict; HttpOnly; Max-Age=2592000; Path=/")
}

func servePage(w http.ResponseWriter, environment, base string) {
	var body bytes.Buffer
	if err := page.Execute(&body, map[string]string{"Environment": environment, "Base": base, "Version": Version}); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	// VS Code sends its policy in two headers, the framing's one its own.
	w.Header().Add("Content-Security-Policy", "default-src 'self'; connect-src 'self' ws: wss: https:;")
	w.Header().Add("Content-Security-Policy", "frame-ancestors 'self'")
	w.Header().Set("X-Frame-Options", "SAMEORIGIN")
	w.Header().Set("Content-Type", "text/html")
	_, _ = w.Write(body.Bytes())
}

// echo sends back every message of a WebSocket's until either end closes it.
func echo(w http.ResponseWriter, r *http.Request) {
	// VS Code checks no Origin.
	socket, err := websocket.Accept(w, r, &websocket.AcceptOptions{InsecureSkipVerify: true})
	if err != nil {
		return
	}
	defer func() { _ = socket.CloseNow() }()
	for {
		kind, message, err := socket.Read(r.Context())
		if err != nil {
			return
		}
		if err := socket.Write(r.Context(), kind, message); err != nil {
			return
		}
	}
}
