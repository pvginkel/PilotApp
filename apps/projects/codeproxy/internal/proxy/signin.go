package proxy

import (
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"slices"
	"time"

	"github.com/golang-jwt/jwt/v5"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

// What the backend checks a sign-in by (its AuthService and settings).
const (
	accessCookie = "access_token"
	editorRole   = "editor"
	clockSkew    = 30 * time.Second
)

// signIn checks that a request comes from someone signed in to Pilot, as the
// backend checks a call of its API, but by the access cookie alone (F194.2).
// It renews nothing.
type signIn struct {
	keys     *keys
	parser   *jwt.Parser
	clientID string
	// origin is Pilot's own site, as a browser names it.
	origin string
}

func newSignIn(cfg config.Config, logger *slog.Logger) (*signIn, error) {
	site, err := url.Parse(cfg.SiteURL)
	if err != nil {
		return nil, err
	}
	return &signIn{
		keys: newKeys(cfg.IssuerURL, logger),
		parser: jwt.NewParser(
			jwt.WithValidMethods([]string{"RS256", "RS384", "RS512"}),
			jwt.WithIssuer(cfg.IssuerURL),
			jwt.WithAudience(cfg.ClientID),
			jwt.WithExpirationRequired(),
			jwt.WithIssuedAt(),
			jwt.WithLeeway(clockSkew),
		),
		clientID: cfg.ClientID,
		origin:   site.Scheme + "://" + site.Host,
	}, nil
}

// claims are what the check reads of an access token of Keycloak's.
type claims struct {
	jwt.RegisteredClaims
	Realm   granted            `json:"realm_access"`
	Clients map[string]granted `json:"resource_access"`
}

type granted struct {
	Roles []string `json:"roles"`
}

// check says why r is refused, nil when it is not.
func (s *signIn) check(r *http.Request) error {
	cookie, err := r.Cookie(accessCookie)
	if err != nil {
		return errors.New("no sign-in")
	}
	var token claims
	if _, err := s.parser.ParseWithClaims(cookie.Value, &token, s.key); err != nil {
		return err
	}
	if token.Subject == "" {
		return errors.New("the sign-in names nobody")
	}
	if !slices.Contains(token.Realm.Roles, editorRole) &&
		!slices.Contains(token.Clients[s.clientID].Roles, editorRole) {
		return fmt.Errorf("the sign-in has no role %q", editorRole)
	}
	// Another site's page can open a WebSocket under the person's cookies, and
	// read it.
	if r.Header.Get("Upgrade") != "" && !slices.Equal(r.Header["Origin"], []string{s.origin}) {
		return fmt.Errorf("a WebSocket of another origin than %s", s.origin)
	}
	return nil
}

// key is the key that verifies token.
func (s *signIn) key(token *jwt.Token) (any, error) {
	id, _ := token.Header["kid"].(string)
	if key := s.keys.key(id); key != nil {
		return key, nil
	}
	return nil, errors.New("no key of Keycloak's to check it by")
}
