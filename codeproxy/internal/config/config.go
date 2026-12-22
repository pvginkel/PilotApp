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
	SignInVar           = "OIDC_ENABLED"
	IssuerURLVar        = "OIDC_ISSUER_URL"
	ClientIDVar         = "OIDC_CLIENT_ID"
	SiteURLVar          = "BASEURL"
	KeySecretVar        = "EXTENSIONS_KEY_SECRET"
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
	// SignInOff leaves every request unchecked, as the backend does with its
	// own sign-in off. Unlike the backend's, the check is on unless told so.
	SignInOff bool
	// IssuerURL is Keycloak's realm, as its tokens name it.
	IssuerURL string
	// ClientID is Pilot's client at Keycloak, whom a token must be meant for.
	ClientID string
	// SiteURL is Pilot's own address.
	SiteURL string
	// KeySecret is the proxy's half of the key each browser's extensions'
	// secrets are encrypted with. Another secret is another key, which loses
	// what every browser stored.
	KeySecret string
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
		IssuerURL:        read(IssuerURLVar),
		ClientID:         read(ClientIDVar),
		SiteURL:          read(SiteURLVar),
		KeySecret:        read(KeySecretVar),
		Port:             DefaultPort,
	}
	var problems []error
	if err := checkURL(cfg.ControllerURL); err != nil {
		problems = append(problems, fmt.Errorf("%s %w", ControllerURLVar, err))
	}
	if cfg.ControllerToken == "" {
		problems = append(problems, fmt.Errorf("%s is not set", ControllerTokenVar))
	}
	if signIn := read(SignInVar); signIn != "" {
		on, err := strconv.ParseBool(signIn)
		if err != nil {
			problems = append(problems, fmt.Errorf("%s must be true or false, not %q", SignInVar, signIn))
		}
		cfg.SignInOff = err == nil && !on
	}
	if !cfg.SignInOff {
		if err := checkURL(cfg.IssuerURL); err != nil {
			problems = append(problems, fmt.Errorf("%s %w", IssuerURLVar, err))
		}
		if cfg.ClientID == "" {
			problems = append(problems, fmt.Errorf("%s is not set", ClientIDVar))
		}
		if err := checkURL(cfg.SiteURL); err != nil {
			problems = append(problems, fmt.Errorf("%s %w", SiteURLVar, err))
		}
	}
	if cfg.KeySecret == "" {
		problems = append(problems, fmt.Errorf("%s is not set", KeySecretVar))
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
