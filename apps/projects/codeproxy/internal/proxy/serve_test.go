package proxy

import (
	"context"
	"io"
	"net"
	"net/http"
	"sync"
	"testing"
	"time"
)

func contextWithCancel(t *testing.T) (context.Context, context.CancelFunc) {
	t.Helper()
	ctx, cancel := context.WithCancel(t.Context())
	t.Cleanup(cancel)
	return ctx, cancel
}

// switched is an editor's address where another handler can take over; with
// nil the connection is dropped with no answer.
type switched struct {
	mu sync.Mutex
	to http.Handler
}

func (s *switched) set(to http.Handler) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.to = to
}

func (s *switched) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	to := s.to
	s.mu.Unlock()
	if to == nil {
		panic(http.ErrAbortHandler)
	}
	to.ServeHTTP(w, r)
}

// serveOn runs the stage's proxy as the program does, at an address of its
// own, until stop is called; ended then gives what Serve returned.
func (s *stage) serveOn() (stop func(), ended <-chan error) {
	s.t.Helper()
	listener, err := (&net.ListenConfig{}).Listen(s.t.Context(), "tcp", "127.0.0.1:0")
	if err != nil {
		s.t.Fatal(err)
	}
	s.url = "http://" + listener.Addr().String()
	ctx, cancel := contextWithCancel(s.t)
	served := make(chan error, 1)
	go func() { served <- s.proxy.Serve(ctx, listener) }()
	return cancel, served
}

func stopped(t *testing.T, ended <-chan error) {
	t.Helper()
	select {
	case err := <-ended:
		if err != nil {
			t.Errorf("Serve returned %v", err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("not stopped within 3 s")
	}
}

func TestAStopEndsTheWebSocketsAtOnce(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	stop, ended := s.serveOn()
	socket, _ := dial(t, s, nil)
	echoes(t, socket, "hello")
	stop()
	stopped(t, ended)
	ctx, cancel := context.WithTimeout(t.Context(), time.Second)
	defer cancel()
	if _, _, err := socket.Read(ctx); err == nil || ctx.Err() != nil {
		t.Errorf("the WebSocket is still open: %v", err)
	}
	if _, err := (&net.Dialer{}).DialContext(t.Context(), "tcp", addressOf(s.url)); err == nil {
		t.Error("the proxy still listens after the stop")
	}
}

func TestAStopLetsAnAnswerUnderWayFinish(t *testing.T) {
	s := newStage(t)
	begun, finish := make(chan struct{}), make(chan struct{})
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, "the start, ")
		_ = http.NewResponseController(w).Flush()
		close(begun)
		<-finish
		_, _ = io.WriteString(w, "the end")
	}))
	stop, ended := s.serveOn()
	got := make(chan answer, 1)
	go func() { got <- s.ask("GET", "/code/"+one) }()
	<-begun
	stop()
	close(finish)
	if answer := <-got; answer.body != "the start, the end" {
		t.Errorf("got %q", answer.body)
	}
	stopped(t, ended)
}

func TestTheHealthIsTheProcesssOwn(t *testing.T) {
	// Nothing listens on the discard port.
	s := newStageAt(t, &fakeController{}, "http://127.0.0.1:9")
	stop, ended := s.serveOn()
	if got := s.ask("GET", "/healthz"); got.StatusCode != http.StatusOK || got.body != "ok\n" {
		t.Errorf("got %d %q", got.StatusCode, got.body)
	}
	refused(t, s.ask("GET", "/code/"+one), http.StatusGatewayTimeout, "VS Code in "+one+" does not answer.")
	if got := s.ask("GET", "/healthz"); got.StatusCode != http.StatusOK {
		t.Errorf("after a refusal: got %d", got.StatusCode)
	}
	stop()
	stopped(t, ended)
}
