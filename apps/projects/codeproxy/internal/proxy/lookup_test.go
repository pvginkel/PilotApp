package proxy

import (
	"io"
	"net/http"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/pvginkel/PilotApp/codeproxy/internal/fakeeditor"
)

const (
	readOne  = "/environments/" + one
	tokenOne = readOne + "/editor/token"
)

// ok checks that the editor answers a page load.
func (s *stage) ok() {
	s.t.Helper()
	if got := s.ask("GET", "/code/"+one); got.StatusCode != http.StatusOK {
		s.t.Fatalf("got %d %s", got.StatusCode, got.body)
	}
}

// age has what is held of the first environment read d earlier.
func (s *stage) age(d time.Duration) {
	h := s.proxy.fleet.of(one)
	h.turn <- struct{}{}
	h.readAt = h.readAt.Add(-d)
	h.tokenReadAt = h.tokenReadAt.Add(-d)
	<-h.turn
}

func TestTheAddressIsKeptFor30SecondsAndTheTokenUntilItIsRefused(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	s.ok()
	s.reads(readOne, tokenOne)
	s.age(29 * time.Second)
	s.ok()
	s.reads()
	s.age(time.Second)
	s.ok()
	s.reads(readOne)
	s.age(24 * time.Hour)
	s.ok()
	s.reads(readOne)
}

func TestAnEditorThatMovedIsFoundAtItsNewAddress(t *testing.T) {
	s := newStage(t)
	switching := &switched{to: fakeeditor.New(editorToken)}
	s.runAt(one, "", editorToken, switching)
	s.ok()
	s.reads(readOne, tokenOne)
	switching.set(nil)
	s.run(one, "", editorToken)
	s.ok()
	s.reads(readOne)
}

func TestAResetsNewPodAndNewTokenAreBothFound(t *testing.T) {
	s := newStage(t)
	switching := &switched{to: fakeeditor.New(editorToken)}
	s.runAt(one, "", editorToken, switching)
	s.ok()
	s.reads(readOne, tokenOne)
	switching.set(nil)
	s.run(one, "", "a new token")
	s.ok()
	s.reads(readOne, tokenOne)
}

func TestAnAddressThatPassedToAnotherEnvironmentIsReadAgain(t *testing.T) {
	s := newStage(t)
	switching := &switched{to: fakeeditor.New(editorToken)}
	s.runAt(one, "", editorToken, switching)
	s.ok()
	another := fakeeditor.New("another's token")
	switching.set(another)
	s.run(one, "", editorToken)
	s.ok()
	if got := another.Arrivals(); len(got) != 1 || got[0].Admitted {
		t.Errorf("the other environment's gate got %+v", got)
	}
}

func TestATokenChangedByAResetIsReadAgainOnce(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	s.ok()
	s.reads(readOne, tokenOne)
	editor.SetToken("a new token")
	s.controller.mu.Lock()
	reset := s.controller.placed[one]
	reset.token = "a new token"
	s.controller.placed[one] = reset
	s.controller.mu.Unlock()
	s.ok()
	s.reads(readOne, tokenOne)
	socket, _ := dial(t, s, nil)
	echoes(t, socket, "hello")
	s.reads()
	editor.SetToken("one the controller does not know")
	if got := s.ask("GET", "/code/"+one); got.StatusCode != http.StatusGatewayTimeout {
		t.Errorf("got %d %s", got.StatusCode, got.body)
	}
	s.reads(readOne, tokenOne)
}

func TestAWebSocketsOpeningFindsANewToken(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	s.ok()
	editor.SetToken("a new token")
	address := s.proxy.fleet.of(one).environment.Capabilities.Editor.Address
	s.controller.place(one, placed{state: "running", address: address, token: "a new token"})
	socket, _ := dial(t, s, nil)
	echoes(t, socket, "hello")
}

func TestABodyIsSentWholeAgainAfterARefusedToken(t *testing.T) {
	s := newStage(t)
	var bodies []string
	gate := fakeeditor.New(editorToken)
	s.runAt(one, "", editorToken, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Editor-Token") != "a new token" {
			// So that the refused try has sent some of the body.
			_, _ = io.CopyN(io.Discard, r.Body, 64<<10)
			gate.ServeHTTP(w, r)
			return
		}
		body, err := io.ReadAll(r.Body)
		if err != nil {
			t.Error(err)
		}
		bodies = append(bodies, string(body))
	}))
	long := strings.Repeat("0123456789", replayLimit/10+1)
	short := long[:replayLimit]
	s.ok()
	gate.SetToken("a new token")
	address := s.proxy.fleet.of(one).environment.Capabilities.Editor.Address
	s.controller.place(one, placed{state: "running", address: address, token: "a new token"})
	if got := s.send("POST", "/code/"+one, short); got.StatusCode != http.StatusOK {
		t.Errorf("a short body: got %d", got.StatusCode)
	}
	if got := s.send("POST", "/code/"+one, long); got.StatusCode != http.StatusOK {
		t.Errorf("a long body, the token held: got %d", got.StatusCode)
	}
	if len(bodies) != 2 || bodies[0] != short || bodies[1] != long {
		t.Errorf("%d bodies arrived, or not as sent", len(bodies))
	}
}

func TestALongBodysRefusalLeavesTheNextRequestTheNewToken(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	s.ok()
	address := s.proxy.fleet.of(one).environment.Capabilities.Editor.Address
	editor.SetToken("a new token")
	s.controller.place(one, placed{state: "running", address: address, token: "a new token"})
	got := s.send("POST", "/code/"+one, strings.Repeat("a", replayLimit+1))
	if got.StatusCode != http.StatusGatewayTimeout {
		t.Errorf("got %d", got.StatusCode)
	}
	if n := len(editor.Arrivals()); n != 2 {
		t.Errorf("%d requests arrived: a body already sent in part was sent again", n)
	}
	s.reads(readOne, tokenOne, readOne, tokenOne)
	s.ok()
	s.reads()
}

func TestAPagesRequestsShareOneRead(t *testing.T) {
	s := newStage(t)
	editor := s.run(one, "", editorToken)
	together := func() {
		t.Helper()
		var all sync.WaitGroup
		for range 20 {
			all.Go(s.ok)
		}
		all.Wait()
	}
	// Slow enough that every request has begun before the first is read.
	s.controller.answering(func(http.ResponseWriter, *http.Request) bool {
		time.Sleep(200 * time.Millisecond)
		return false
	})
	together()
	s.reads(readOne, tokenOne)
	editor.SetToken("a new token")
	address := s.proxy.fleet.of(one).environment.Capabilities.Editor.Address
	s.controller.place(one, placed{state: "running", address: address, token: "a new token"})
	together()
	s.reads(readOne, tokenOne)
}

func TestABrowserThatLeavesCostsTheOthersNothing(t *testing.T) {
	s := newStage(t)
	s.run(one, "", editorToken)
	reading, release := make(chan struct{}), make(chan struct{})
	t.Cleanup(func() { close(release) })
	var read atomic.Bool
	s.controller.answering(func(http.ResponseWriter, *http.Request) bool {
		if !read.Swap(true) {
			close(reading)
			<-release
		}
		return false
	})
	ctx, leave := contextWithCancel(t)
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, s.url+"/code/"+one, nil)
	if err != nil {
		t.Fatal(err)
	}
	left := make(chan error, 1)
	go func() {
		response, err := http.DefaultClient.Do(request)
		if err == nil {
			_ = response.Body.Close()
		}
		left <- err
	}()
	<-reading
	leave()
	if err := <-left; err == nil {
		t.Error("the browser that left got an answer")
	}
	s.ok()
	if log := s.log.String(); strings.Contains(log, "refused") {
		t.Errorf("logged a refusal: %s", log)
	}
}
