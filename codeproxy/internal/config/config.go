// Package config reads the editors' proxy's configuration from its
// environment. A setting the backend has too carries the backend's name.
package config

import (
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
)

// The variables the proxy reads.
const (
	ControllerURLVar    = "CONTROLLER_URL"
	ControllerTokenVar  = "CONTROLLER_TOKEN"
	ControllerCAFileVar = "CONTROLLER_CA_FILE"
	PortVar             = "PORT"
)

// DefaultPort is where the proxy listens unless PORT says otherwise.
const DefaultPort = 3504

// Config is the proxy's configuration.
type Config struct {
	// ControllerURL is the base URL of the stage's KubeCoder controller, with
	// no trailing slash.
	ControllerURL string
	// ControllerToken is Pilot's client credential at the controller.
	ControllerToken string
	// ControllerCAFile is a PEM file of the CAs that verify the controller's
	// certificate; empty leaves it to the system's.
	ControllerCAFile string
	// Port is the port the proxy listens on.
	Port int
}

// FromEnv reads the configuration through lookup, os.LookupEnv's shape, and
// names every variable that is missing or malformed in its error.
func FromEnv(lookup func(string) (string, bool)) (Config, error) {
	read := func(name string) string {
		value, _ := lookup(name)
		return value
	}
	cfg := Config{
		ControllerURL:    strings.TrimRight(read(ControllerURLVar), "/"),
		ControllerToken:  read(ControllerTokenVar),
		ControllerCAFile: read(ControllerCAFileVar),
		Port:             DefaultPort,
	}
	var problems []error
	if err := checkURL(cfg.ControllerURL); err != nil {
		problems = append(problems, fmt.Errorf("%s %w", ControllerURLVar, err))
	}
	if cfg.ControllerToken == "" {
		problems = append(problems, fmt.Errorf("%s is not set", ControllerTokenVar))
	}
	if port := read(PortVar); port != "" {
		number, err := strconv.ParseUint(port, 10, 16)
		if err != nil || number == 0 {
			problems = append(problems, fmt.Errorf("%s must be a port number, not %q", PortVar, port))
		}
		cfg.Port = int(number)
	}
	return cfg, errors.Join(problems...)
}

// checkURL says what keeps value from being a base URL that a path can be
// put after.
func checkURL(value string) error {
	if value == "" {
		return errors.New("is not set")
	}
	parsed, err := url.Parse(value)
	if err != nil {
		return fmt.Errorf("is not a URL: %w", err)
	}
	served := parsed.Host != "" && (parsed.Scheme == "http" || parsed.Scheme == "https")
	if !served || parsed.User != nil || strings.ContainsAny(value, "?#") {
		return fmt.Errorf("must be an http or https URL with no user, query or fragment, not %q", parsed.Redacted())
	}
	return nil
}
