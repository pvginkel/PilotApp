// Package proxy publishes the editor of every environment of a stage's fleet
// under /code/<environment id> of Pilot's origin (F194): what the browser asks
// there goes to the environment's own editor, through KubeCoder's gate in
// front of it, on a token no browser sees.
package proxy

import (
	"context"
	"errors"
	"io"
	"log"
	"log/slog"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

// prefix is what every editor's path is under, KubeCoder's.
const prefix = "/code/"

// healthPath answers for the process alone: what the proxy cannot reach costs
// the editors, never Pilot's pod.
const healthPath = "/healthz"

// The proxy's bounds.
const (
	// answerLimit is how long a request may wait for the editor's answer to
	// begin, everything done for it counted in.
	answerLimit = 10 * time.Second
	// dialLimit is how much of that a connection to an editor may take, so
	// that an address nobody is at leaves time for the one that replaced it.
	dialLimit = 3 * time.Second
	// headerLimit is how long a request's headers may take to arrive.
	headerLimit = 30 * time.Second
	// drainLimit is how long a stop waits for the answers under way.
	drainLimit = 5 * time.Second
)

// Proxy answers under /code/ with the editors of its stage's fleet.
type Proxy struct {
	// signIn is who gets in; nil lets everyone in.
	signIn  *signIn
	minter  minter
	fleet   *fleet
	editors http.RoundTripper
	logger  *slog.Logger
	// errors is where net/http logs.
	errors *log.Logger
	// limit is answerLimit, but in a test.
	limit time.Duration
	// sockets ends with the proxy, and every open WebSocket with it.
	sockets    context.Context
	endSockets context.CancelFunc
}

// New readies the proxy cfg configures. It asks the controller and Keycloak
// nothing until it is asked for an editor.
func New(cfg config.Config, logger *slog.Logger) (*Proxy, error) {
	controller, err := newController(cfg)
	if err != nil {
		return nil, err
	}
	var checked *signIn
	if !cfg.SignInOff {
		if checked, err = newSignIn(cfg, logger); err != nil {
			return nil, err
		}
	}
	sockets, endSockets := context.WithCancel(context.Background())
	return &Proxy{
		signIn: checked,
		minter: newMinter(cfg),
		fleet:  newFleet(controller),
		editors: &http.Transport{
			DialContext: (&net.Dialer{Timeout: dialLimit}).DialContext,
			// An answer is never decompressed on the way.
			DisableCompression: true,
			// A page of VS Code's asks for its files all at once.
			MaxIdleConnsPerHost: 16,
			IdleConnTimeout:     90 * time.Second,
		},
		logger:     logger,
		errors:     slog.NewLogLogger(logger.Handler(), slog.LevelWarn),
		limit:      answerLimit,
		sockets:    sockets,
		endSockets: endSockets,
	}, nil
}

// Serve answers on listener until ctx is done. It then ends the WebSockets at
// once, since VS Code reconnects by itself, and gives the other answers under
// way drainLimit.
func (p *Proxy) Serve(ctx context.Context, listener net.Listener) error {
	server := &http.Server{Handler: p, ReadHeaderTimeout: headerLimit, ErrorLog: p.errors}
	server.RegisterOnShutdown(p.endSockets)
	served := make(chan error, 1)
	go func() { served <- server.Serve(listener) }()
	select {
	case err := <-served:
		return err
	case <-ctx.Done():
	}
	drained, cancel := context.WithTimeout(context.Background(), drainLimit)
	defer cancel()
	err := server.Shutdown(drained)
	if errors.Is(err, context.DeadlineExceeded) {
		return server.Close()
	}
	return err
}

func (p *Proxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.RequestURI == healthPath {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		_, _ = io.WriteString(w, "ok\n")
		return
	}
	id := environmentID(r.RequestURI)
	if id == "" {
		http.NotFound(w, r)
		return
	}
	x := &exchange{proxy: p, w: w, id: id, name: id, page: isPageLoad(r), began: time.Now()}
	if p.signIn != nil {
		if err := p.signIn.check(r); err != nil {
			x.refuse(notSignedIn, err)
			return
		}
	}
	if !isID(id) {
		x.refuse(notInFleet(id), errors.New("not an environment's id"))
		return
	}
	if r.URL.Path == prefix+id+mintPath {
		x.mint(r)
		return
	}
	x.carry(r)
}

// environmentID is the environment the request's target names, the segment
// after /code/, decoded; "" when the target is not under it.
func environmentID(target string) string {
	rest, under := strings.CutPrefix(target, prefix)
	if !under {
		return ""
	}
	if end := strings.IndexAny(rest, "/?"); end >= 0 {
		rest = rest[:end]
	}
	// The server has read the target as a URL, so every escape in it is one.
	id, _ := url.PathUnescape(rest)
	return id
}
