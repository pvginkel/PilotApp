package proxy

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

// errNotInFleet is the controller's word that it holds no environment of an
// id.
var errNotInFleet = errors.New("the controller holds no such environment")

// controller makes the two reads the proxy asks of its stage's KubeCoder
// controller, under Pilot's client credential: an environment, and its
// editor's token.
type controller struct {
	base  string
	token string
	http  *http.Client
}

func newController(cfg config.Config) (*controller, error) {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	if cfg.ControllerCAFile != "" {
		pem, err := os.ReadFile(cfg.ControllerCAFile)
		if err != nil {
			return nil, fmt.Errorf("cannot read the controller's CAs: %w", err)
		}
		roots := x509.NewCertPool()
		if !roots.AppendCertsFromPEM(pem) {
			return nil, fmt.Errorf("%s holds no certificate in PEM", cfg.ControllerCAFile)
		}
		transport.TLSClientConfig = &tls.Config{RootCAs: roots}
	}
	return &controller{
		base:  cfg.ControllerURL,
		token: cfg.ControllerToken,
		http:  &http.Client{Transport: transport},
	}, nil
}

// environment is what the proxy reads of a KubeCoder environment. The name is
// empty for one that has none.
type environment struct {
	Name         string `json:"name"`
	Capabilities struct {
		Editor struct {
			State    string `json:"state"`
			Address  string `json:"address"`
			BasePath string `json:"basePath"`
		} `json:"editor"`
	} `json:"capabilities"`
}

// running says whether the environment's editor runs, which an environment
// that is not running never has.
func (e environment) running() bool {
	return e.Capabilities.Editor.State == "running"
}

// environment reads the environment id names, which is an environment's id
// (isID); errNotInFleet when the controller holds none.
func (c *controller) environment(ctx context.Context, id string) (environment, error) {
	var read environment
	err := c.read(ctx, "/environments/"+id, &read)
	return read, err
}

// editorToken reads the token the gate of the environment's editor admits.
func (c *controller) editorToken(ctx context.Context, id string) (string, error) {
	var read struct {
		Token string `json:"token"`
	}
	err := c.read(ctx, "/environments/"+id+"/editor/token", &read)
	return read.Token, err
}

func (c *controller) read(ctx context.Context, path string, into any) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, c.base+path, nil)
	if err != nil {
		return err
	}
	request.Header.Set("Authorization", "Bearer "+c.token)
	response, err := c.http.Do(request)
	if err != nil {
		return fmt.Errorf("the controller did not answer: %w", err)
	}
	defer func() { _ = response.Body.Close() }()
	if response.StatusCode != http.StatusOK {
		kind, err := problemType(response)
		if err != nil {
			return err
		}
		if response.StatusCode == http.StatusNotFound && kind == "not-found" {
			return errNotInFleet
		}
		return fmt.Errorf("the controller answered %d %q to %s", response.StatusCode, kind, path)
	}
	if err := json.NewDecoder(response.Body).Decode(into); err != nil {
		return fmt.Errorf("cannot read the controller's answer to %s: %w", path, err)
	}
	return nil
}
