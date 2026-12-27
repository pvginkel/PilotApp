package proxy

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"net/http"
	"strings"
	"time"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

// mintPath is where, under an editor's path, VS Code's page asks for the key
// it encrypts its extensions' secrets with. VS Code's server names the path to
// the page in its cookie vscode-secret-key-path.
const mintPath = "/_vscode-cli/mint-key"

// halfCookie holds the browser's half of that key. A name that begins as VS
// Code's own do would go on to the editors.
const halfCookie = "editor-key-half"

// halfLife is how long a browser is asked to keep its half, the longest a
// browser keeps any cookie.
const halfLife = 400 * 24 * time.Hour

// minter makes the key of a browser's extensions' secrets, one for every
// environment's editor (F194.8). VS Code keeps those secrets in one store per
// browser and empties it when its key does not open it, so nothing may change
// how a key is made.
type minter struct {
	secret []byte
	// secure says that Pilot's site is https, where the half goes over nothing
	// else.
	secure bool
}

func newMinter(cfg config.Config) minter {
	return minter{secret: []byte(cfg.KeySecret), secure: strings.HasPrefix(cfg.SiteURL, "https://")}
}

func (m minter) key(half string) []byte {
	mac := hmac.New(sha256.New, m.secret)
	mac.Write([]byte(half))
	return mac.Sum(nil)
}

// cookie keeps half in the browser for another halfLife.
func (m minter) cookie(half string) *http.Cookie {
	return &http.Cookie{
		Name: halfCookie, Value: half, Path: strings.TrimSuffix(prefix, "/"), MaxAge: int(halfLife.Seconds()),
		Secure: m.secure, HttpOnly: true, SameSite: http.SameSiteStrictMode,
	}
}

// mint answers r, VS Code's request for the key, in the place of its server.
// It takes a POST alone, as VS Code's page sends it: a link on another site
// is a GET, which brings the person's sign-in but not the browser's half, and
// a new one would take its place.
func (x *exchange) mint(r *http.Request) {
	status := http.StatusOK
	defer func() { x.logAnswer(status) }()
	if r.Method != http.MethodPost {
		status = http.StatusMethodNotAllowed
		x.w.Header().Set("Allow", http.MethodPost)
		x.w.WriteHeader(status)
		return
	}
	var half string
	if cookie, err := r.Cookie(halfCookie); err == nil {
		half = cookie.Value
	}
	if half == "" {
		half = rand.Text()
	}
	http.SetCookie(x.w, x.proxy.minter.cookie(half))
	x.w.Header().Set("Cache-Control", "no-store")
	x.w.Header().Set("Content-Type", "application/octet-stream")
	_, _ = x.w.Write(x.proxy.minter.key(half))
}
