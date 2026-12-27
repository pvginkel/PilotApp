package proxy

import (
	"crypto/rand"
	"crypto/rsa"
	"encoding/base64"
	"encoding/json"
	"math/big"
	"net/http"
	"sync"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
)

const (
	client = "example-client"
	site   = "https://pilot.example.test"
)

// The keys tokens are signed with, made once: a key takes a while under -race.
var (
	firstKey  = sync.OnceValue(newSigningKey)
	secondKey = sync.OnceValue(newSigningKey)
)

func newSigningKey() *rsa.PrivateKey {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		panic(err)
	}
	return key
}

// fakeKeycloak plays the two routes a realm publishes its keys on.
type fakeKeycloak struct {
	url string

	mu        sync.Mutex
	published []map[string]string
	asked     int
	// instead answers a request in the routes' place where it says true.
	instead func(w http.ResponseWriter, r *http.Request) bool
}

func newKeycloak(t *testing.T) *fakeKeycloak {
	k := &fakeKeycloak{}
	k.url = serving(t, k) + "/realms/example"
	k.publish(asPublished("first", "sig", firstKey()))
	return k
}

// asPublished is key's public half as Keycloak publishes it.
func asPublished(id, use string, key *rsa.PrivateKey) map[string]string {
	return map[string]string{
		"kid": id, "kty": "RSA", "alg": "RS256", "use": use,
		"n": base64.RawURLEncoding.EncodeToString(key.N.Bytes()),
		"e": base64.RawURLEncoding.EncodeToString(big.NewInt(int64(key.E)).Bytes()),
	}
}

func (k *fakeKeycloak) publish(keys ...map[string]string) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.published = keys
}

func (k *fakeKeycloak) answering(instead func(w http.ResponseWriter, r *http.Request) bool) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.instead = instead
}

// silent has Keycloak answer nothing but an error.
func (k *fakeKeycloak) silent() {
	k.answering(func(w http.ResponseWriter, _ *http.Request) bool {
		w.WriteHeader(http.StatusServiceUnavailable)
		return true
	})
}

// reads is how often the keys were asked for.
func (k *fakeKeycloak) reads() int {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.asked
}

func (k *fakeKeycloak) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	k.mu.Lock()
	if r.URL.Path == "/realms/example/certs" {
		k.asked++
	}
	published, instead := k.published, k.instead
	k.mu.Unlock()
	switch {
	case instead != nil && instead(w, r):
	case r.URL.Path == "/realms/example/.well-known/openid-configuration":
		_ = json.NewEncoder(w).Encode(map[string]string{"issuer": k.url, "jwks_uri": k.url + "/certs"})
	case r.URL.Path == "/realms/example/certs":
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": published})
	default:
		http.NotFound(w, r)
	}
}

// person is the claims of the access token of someone holding the client's
// editor role, as Keycloak gives them, with changes made; a nil leaves the
// claim out.
func (k *fakeKeycloak) person(changes jwt.MapClaims) jwt.MapClaims {
	now := time.Now()
	held := jwt.MapClaims{
		"iss": k.url, "aud": []string{client, "account"}, "sub": "example-subject", "typ": "Bearer",
		"iat": now.Unix(), "exp": now.Add(5 * time.Minute).Unix(),
		"realm_access":    map[string]any{"roles": []string{"offline_access"}},
		"resource_access": map[string]any{client: map[string]any{"roles": []string{"editor"}}},
	}
	for name, value := range changes {
		held[name] = value
		if value == nil {
			delete(held, name)
		}
	}
	return held
}

func signed(t *testing.T, method jwt.SigningMethod, keyID string, key any, held jwt.MapClaims) string {
	t.Helper()
	token := jwt.NewWithClaims(method, held)
	token.Header["kid"] = keyID
	text, err := token.SignedString(key)
	if err != nil {
		t.Fatal(err)
	}
	return text
}

// signIn is the access cookie of someone with the claims, signed by the first
// key.
func (k *fakeKeycloak) signIn(t *testing.T, changes jwt.MapClaims) string {
	t.Helper()
	return "Cookie: access_token=" + signed(t, jwt.SigningMethodRS256, "first", firstKey(), k.person(changes))
}

// newCheckedStage is a stage that checks the sign-in, with a Keycloak of its
// own.
func newCheckedStage(t *testing.T) (*stage, *fakeKeycloak) {
	t.Helper()
	keycloak := newKeycloak(t)
	return newStageAgainst(t, keycloak.url), keycloak
}

func newStageAgainst(t *testing.T, issuer string) *stage {
	t.Helper()
	controller := &fakeController{placed: map[string]placed{}}
	return newStageOf(t, controller, config.Config{
		ControllerURL: serving(t, controller), IssuerURL: issuer, ClientID: client, SiteURL: site,
	})
}
