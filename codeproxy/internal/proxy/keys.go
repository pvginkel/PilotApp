package proxy

import (
	"context"
	"crypto/rsa"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"log/slog"
	"math/big"
	"net/http"
	"sync"
	"time"
)

// The reads of Keycloak's keys.
const (
	// keysLife is how long the keys are used before they are read again.
	keysLife = 5 * time.Minute
	// keysPause is the least time from one read to the next, so that tokens
	// naming made-up keys, or a Keycloak that does not answer, cost one read.
	keysPause = 10 * time.Second
	// keysLimit is how long a read may take, half of answerLimit.
	keysLimit = 5 * time.Second
)

// keys holds, in memory, the keys Keycloak publishes for its tokens'
// signatures, by their ids.
type keys struct {
	issuer string
	logger *slog.Logger
	mu     sync.Mutex
	// held stays as it is when a read fails.
	held   map[string]*rsa.PublicKey
	readAt time.Time
	// askedAt is when the last read began, one that failed included.
	askedAt time.Time
	// reading is closed when the read under way ends; nil when none is.
	reading chan struct{}
}

func newKeys(issuer string, logger *slog.Logger) *keys {
	return &keys{issuer: issuer, logger: logger}
}

// key is the key of an id, nil when Keycloak publishes none or has given no
// keys yet. An id not held, or keys older than keysLife, wait for a read.
func (k *keys) key(id string) *rsa.PublicKey {
	k.mu.Lock()
	defer k.mu.Unlock()
	key, held := k.held[id]
	if held && time.Since(k.readAt) < keysLife {
		return key
	}
	if k.reading == nil && time.Since(k.askedAt) >= keysPause {
		k.askedAt, k.reading = time.Now(), make(chan struct{})
		// It is not the request's own: others wait for it too.
		go k.read(k.reading)
	}
	if reading := k.reading; reading != nil {
		k.mu.Unlock()
		<-reading
		k.mu.Lock()
	}
	return k.held[id]
}

func (k *keys) read(done chan struct{}) {
	ctx, cancel := context.WithTimeout(context.Background(), keysLimit)
	defer cancel()
	published, err := k.published(ctx)
	k.mu.Lock()
	defer k.mu.Unlock()
	if err != nil {
		k.logger.Warn("cannot read Keycloak's keys", "error", err)
	} else {
		k.held, k.readAt = published, k.askedAt
	}
	k.reading = nil
	close(done)
}

// published reads the keys from where the realm says it publishes them.
func (k *keys) published(ctx context.Context) (map[string]*rsa.PublicKey, error) {
	var realm struct {
		KeysURL string `json:"jwks_uri"`
	}
	if err := readJSON(ctx, k.issuer+"/.well-known/openid-configuration", &realm); err != nil {
		return nil, err
	}
	var set struct {
		Keys []publishedKey `json:"keys"`
	}
	if err := readJSON(ctx, realm.KeysURL, &set); err != nil {
		return nil, err
	}
	signing := map[string]*rsa.PublicKey{}
	for _, each := range set.Keys {
		if each.Kind != "RSA" || each.ID == "" || (each.Use != "" && each.Use != "sig") {
			continue
		}
		key, err := each.rsa()
		if err != nil {
			return nil, fmt.Errorf("the key %q: %w", each.ID, err)
		}
		signing[each.ID] = key
	}
	return signing, nil
}

// publishedKey is a key as a JSON Web Key Set holds it. The modulus and the
// exponent are an RSA key's.
type publishedKey struct {
	ID       string `json:"kid"`
	Kind     string `json:"kty"`
	Use      string `json:"use"`
	Modulus  string `json:"n"`
	Exponent string `json:"e"`
}

func (p publishedKey) rsa() (*rsa.PublicKey, error) {
	modulus, err := base64.RawURLEncoding.DecodeString(p.Modulus)
	if err != nil {
		return nil, fmt.Errorf("its modulus: %w", err)
	}
	exponent, err := base64.RawURLEncoding.DecodeString(p.Exponent)
	if err != nil {
		return nil, fmt.Errorf("its exponent: %w", err)
	}
	return &rsa.PublicKey{
		N: new(big.Int).SetBytes(modulus), E: int(new(big.Int).SetBytes(exponent).Int64()),
	}, nil
}

func readJSON(ctx context.Context, address string, into any) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return err
	}
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return err
	}
	defer func() { _ = response.Body.Close() }()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("%s answered %d", address, response.StatusCode)
	}
	if err := json.NewDecoder(response.Body).Decode(into); err != nil {
		return fmt.Errorf("cannot read the answer of %s: %w", address, err)
	}
	return nil
}
