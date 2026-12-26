package proxy

import (
	"context"
	"errors"
	"fmt"
	"regexp"
	"sync"
	"time"
)

// addressLife is how long an editor's address is used before it is read
// again.
const addressLife = 30 * time.Second

// idShape is an environment's id as KubeCoder makes one, a DNS label.
var idShape = regexp.MustCompile(`^[a-z0-9-]{1,63}$`)

// isID says whether id can be an environment's. What is not is never asked of
// the controller, so nothing in an address picks another route of its.
func isID(id string) bool {
	return idShape.MatchString(id)
}

// editor is where an environment's editor is reached, and the token its gate
// admits.
type editor struct {
	// name is the environment's display name, "" when it has none.
	name     string
	address  string
	basePath string
	token    string
}

// doubt is what a try at an editor put in doubt of what is held of it.
type doubt int

const (
	// noDoubt is before any try.
	noDoubt doubt = iota
	// addressDoubted: no editor answered there.
	addressDoubted
	// tokenDoubted: the gate at the address refused the token. The address is
	// in doubt with it, since a pod's can pass to another environment's.
	tokenDoubted
)

// fleet holds, in memory alone, what the proxy has read of the environments
// of its stage's controller (design 8 decision 3).
type fleet struct {
	controller *controller
	mu         sync.Mutex
	held       map[string]*held
}

// held is what is held of one environment. Who fills turn has it to
// themselves, so that a page's many requests share one read.
type held struct {
	turn        chan struct{}
	environment environment
	readAt      time.Time
	token       string
	tokenReadAt time.Time
}

func newFleet(c *controller) *fleet {
	return &fleet{controller: c, held: map[string]*held{}}
}

// editor is the environment's running editor, for a request that began when
// it says: from what is held, or from the controller, where nothing is held,
// the address is older than addressLife, or a try doubted what is held. What
// was read since the request began is not read again. The name the controller
// gave comes with an error too.
func (f *fleet) editor(ctx context.Context, id string, began time.Time, doubted doubt) (editor, error) {
	h := f.of(id)
	select {
	case h.turn <- struct{}{}:
		defer func() { <-h.turn }()
	case <-ctx.Done():
		return editor{}, context.Cause(ctx)
	}
	if h.readAt.Before(began) &&
		(doubted != noDoubt || !h.environment.running() || time.Since(h.readAt) >= addressLife) {
		at := time.Now()
		read, err := f.controller.environment(ctx, id)
		if errors.Is(err, errNotInFleet) {
			f.drop(id)
		}
		if err != nil {
			return editor{name: h.environment.Name}, err
		}
		h.environment, h.readAt = read, at
	}
	running := h.environment.Capabilities.Editor
	found := editor{name: h.environment.Name, address: running.Address, basePath: running.BasePath}
	if !h.environment.running() {
		return found, fmt.Errorf("the environment's editor is %q", running.State)
	}
	if h.token == "" || (doubted == tokenDoubted && h.tokenReadAt.Before(began)) {
		at := time.Now()
		token, err := f.controller.editorToken(ctx, id)
		if err != nil {
			return found, err
		}
		h.token, h.tokenReadAt = token, at
	}
	found.token = h.token
	return found, nil
}

func (f *fleet) of(id string) *held {
	f.mu.Lock()
	defer f.mu.Unlock()
	h, ok := f.held[id]
	if !ok {
		h = &held{turn: make(chan struct{}, 1)}
		f.held[id] = h
	}
	return h
}

func (f *fleet) drop(id string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	delete(f.held, id)
}
