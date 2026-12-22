package proxy

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httputil"
	"time"
)

// replayLimit bounds the body the proxy keeps for a second try at an editor.
const replayLimit = 1 << 20

// exchange is one request for an environment's editor and its answer. It is
// the transport of the reverse proxy that carries the two, so that the
// lookup, and a second try, stand between the browser's request and the
// answer that goes back.
type exchange struct {
	proxy *Proxy
	w     http.ResponseWriter
	id    string
	// name is what a person knows the environment by: its name once the
	// controller gave one, until then its id.
	name  string
	page  bool
	began time.Time
	// limit ends the exchange unless the editor's answer begins first.
	limit *time.Timer
	end   context.CancelCauseFunc
	// once says the request cannot be sent a second time: its body is longer
	// than replayLimit.
	once bool
	// basePath is the path of the editor that answered.
	basePath string
}

// carry takes r to the editor and brings its answer back, or refuses.
func (x *exchange) carry(r *http.Request) {
	browser := r.Context()
	ctx, end := context.WithCancelCause(browser)
	defer end(nil)
	x.end = end
	x.limit = time.AfterFunc(time.Until(x.began.Add(x.proxy.limit)), func() {
		end(fmt.Errorf("no answer within %s", x.proxy.limit))
	})
	defer x.limit.Stop()
	r = r.WithContext(ctx)
	if err := x.readAhead(r); err != nil {
		x.refuse(noAnswer(x.name), fmt.Errorf("cannot read the request's body: %w", err))
		return
	}
	reverse := &httputil.ReverseProxy{
		Rewrite:        rewrite,
		Transport:      x,
		ModifyResponse: x.answered,
		ErrorHandler: func(_ http.ResponseWriter, _ *http.Request, err error) {
			// A browser that is gone reads no answer, and no editor failed it.
			if browser.Err() == nil {
				x.failed(err)
			}
		},
		ErrorLog: x.proxy.errors,
	}
	reverse.ServeHTTP(x.w, r)
}

// readAhead reads r's body before it is sent, so that it can be sent again. A
// body longer than replayLimit goes as it comes, once.
func (x *exchange) readAhead(r *http.Request) error {
	if r.ContentLength == 0 {
		return nil
	}
	reads := http.NewResponseController(x.w)
	if err := reads.SetReadDeadline(x.began.Add(x.proxy.limit)); err != nil {
		return err
	}
	start, err := io.ReadAll(io.LimitReader(r.Body, replayLimit+1))
	if err != nil {
		return err
	}
	if err := reads.SetReadDeadline(time.Time{}); err != nil {
		return err
	}
	if len(start) > replayLimit {
		x.once = true
		r.Body = struct {
			io.Reader
			io.Closer
		}{io.MultiReader(bytes.NewReader(start), r.Body), r.Body}
		return nil
	}
	r.GetBody = func() (io.ReadCloser, error) { return io.NopCloser(bytes.NewReader(start)), nil }
	return nil
}

// RoundTrip is the editor's answer to out. A try that fails has what it put in
// doubt read again, and is made again where that changed anything.
func (x *exchange) RoundTrip(out *http.Request) (*http.Response, error) {
	ctx := out.Context()
	var tried editor
	var failure error
	doubted := noDoubt
	for {
		found, err := x.proxy.fleet.editor(ctx, x.id, x.began, doubted)
		if found.name != "" {
			x.name = found.name
		}
		if err != nil {
			return nil, err
		}
		if failure != nil && (x.once || (found.address == tried.address && found.token == tried.token)) {
			return nil, failure
		}
		tried = found
		var answer *http.Response
		answer, doubted, failure = x.try(out, found)
		if failure == nil {
			if !x.limit.Stop() {
				_ = answer.Body.Close()
				return nil, context.Cause(ctx)
			}
			x.basePath = found.basePath
			return answer, nil
		}
		if ctx.Err() != nil {
			return nil, context.Cause(ctx)
		}
	}
}

// try sends out to the editor at. The gate's own answers are failures, each
// with the doubt it leaves; every other answer is the editor's.
func (x *exchange) try(out *http.Request, at editor) (*http.Response, doubt, error) {
	request := out.Clone(out.Context())
	request.URL.Host = at.address
	request.Header.Set(editorTokenHeader, at.token)
	if out.GetBody != nil {
		body, err := out.GetBody()
		if err != nil {
			return nil, noDoubt, err
		}
		request.Body = body
	}
	answer, err := x.proxy.editors.RoundTrip(request)
	if err != nil {
		return nil, addressDoubted, err
	}
	kind, err := gateProblem(answer)
	if err != nil {
		_ = answer.Body.Close()
		return nil, addressDoubted, err
	}
	switch kind {
	case tokenRefused:
		_ = answer.Body.Close()
		return nil, tokenDoubted, errors.New("the gate refused the token")
	case editorUnreachable:
		_ = answer.Body.Close()
		return nil, addressDoubted, errors.New("the gate cannot reach the editor")
	}
	return answer, noDoubt, nil
}

// answered readies the editor's answer for the browser: as sent, but its
// cookies pinned to the editor's path.
func (x *exchange) answered(answer *http.Response) error {
	pinCookies(answer.Header, x.basePath)
	if _, typed := answer.Header["Content-Type"]; !typed {
		// net/http makes up a type for an answer with none, unless told so.
		x.w.Header()["Content-Type"] = nil
	}
	if answer.StatusCode == http.StatusSwitchingProtocols {
		x.endWithProxy(answer.Request.Context())
	}
	x.logAnswer(answer.StatusCode)
	return nil
}

func (x *exchange) logAnswer(status int) {
	x.proxy.logger.Info("answered", "environment", x.id, "status", status, "took", time.Since(x.began))
}

// endWithProxy ends the exchange, a WebSocket's, once the proxy stops.
func (x *exchange) endWithProxy(ctx context.Context) {
	forget := context.AfterFunc(x.proxy.sockets, func() { x.end(errors.New("the proxy stopped")) })
	context.AfterFunc(ctx, func() { forget() })
}

// failed answers for an editor that did not.
func (x *exchange) failed(err error) {
	if errors.Is(err, errNotInFleet) {
		x.refuse(notInFleet(x.id), err)
		return
	}
	x.refuse(noAnswer(x.name), err)
}

func (x *exchange) refuse(with refusal, reason error) {
	x.proxy.logger.Warn("refused", "environment", x.id, "status", with.status, "took", time.Since(x.began),
		"reason", reason)
	if err := with.write(x.w, x.page); err != nil {
		x.proxy.logger.Warn("cannot answer the browser", "environment", x.id, "error", err)
	}
}
