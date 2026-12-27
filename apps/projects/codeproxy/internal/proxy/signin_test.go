package proxy

import (
	"net/http"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

const signInPage = `Sign in to Pilot to open VS Code. <a href="/" target="_top">Open Pilot</a>`

// upgrade is the headers of a WebSocket's opening by a page of origin's.
func upgrade(origin string) []string {
	return []string{
		"Connection: Upgrade", "Upgrade: websocket", "Sec-WebSocket-Version: 13",
		"Sec-WebSocket-Key: ZXhhbXBsZS1rZXktMDAxNg==", "Sec-Fetch-Mode: websocket", "Origin: " + origin,
	}
}

func roles(names ...string) map[string]any {
	return map[string]any{"roles": names}
}

// turnedAway checks that every kind of request with headers is refused for
// want of a sign-in, and that neither the controller nor an editor hears of it.
func turnedAway(t *testing.T, s *stage, headers ...string) {
	t.Helper()
	page := s.ask("GET", "/code/"+one, headers...)
	refused(t, page, http.StatusUnauthorized, signInPage)
	if set := page.Header.Values("Set-Cookie"); set != nil {
		t.Errorf("the refusal set %q", set)
	}
	for kind, asked := range map[string]answer{
		"a script's":  s.ask("GET", "/code/"+one+"/x.js", append(headers, "Sec-Fetch-Mode: no-cors")...),
		"a fetch":     s.ask("POST", "/code/"+one+"/x", append(headers, "Sec-Fetch-Mode: cors")...),
		"a WebSocket": s.ask("GET", socketPath, append(upgrade(site), headers...)...),
		"the key's":   s.ask("POST", mintOf(one), append(headers, "Sec-Fetch-Mode: cors")...),
	} {
		if asked.StatusCode != http.StatusUnauthorized || asked.body != "" || asked.Header.Values("Set-Cookie") != nil {
			t.Errorf("%s: got %d %q, setting %q", kind, asked.StatusCode, asked.body, asked.Header.Values("Set-Cookie"))
		}
	}
	s.reads()
}

func TestWhoeverIsSignedInReachesEveryEditor(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	s.run(two, "", "example-token-of-two")
	for name, changes := range map[string]jwt.MapClaims{
		"the client's role": nil,
		"the realm's role":  {"realm_access": roles("editor"), "resource_access": nil},
		"one audience":      {"aud": client},
		"just expired":      {"exp": time.Now().Add(-20 * time.Second).Unix()},
		"just issued":       {"iat": time.Now().Add(20 * time.Second).Unix(), "nbf": time.Now().Add(20 * time.Second).Unix()},
	} {
		cookie := keycloak.signIn(t, changes)
		for _, id := range []string{one, two} {
			if got := s.ask("GET", "/code/"+id, cookie); got.StatusCode != http.StatusOK {
				t.Errorf("%s: %s answered %d", name, id, got.StatusCode)
			}
		}
	}
	_, value, _ := strings.Cut(keycloak.signIn(t, nil), ": ")
	socket, _ := dial(t, s, http.Header{"Cookie": {value}, "Origin": {site}})
	echoes(t, socket, "hello")
}

func TestEveryOtherRequestIsRefusedBeforeAnyLookup(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	editor := s.run(one, "", editorToken)
	token := strings.TrimPrefix(keycloak.signIn(t, nil), "Cookie: access_token=")
	ago := func(d time.Duration) int64 { return time.Now().Add(-d).Unix() }
	parts := strings.Split(token, ".")
	for name, headers := range map[string][]string{
		"no sign-in":               nil,
		"a bearer":                 {"Authorization: Bearer " + token},
		"another cookie":           {"Cookie: id_token=" + token + "; refresh_token=" + token},
		"no token":                 {"Cookie: access_token=example"},
		"an empty cookie":          {"Cookie: access_token="},
		"a test session":           {"Cookie: access_token=test-session-example"},
		"no role":                  {keycloak.signIn(t, jwt.MapClaims{"resource_access": nil})},
		"another role":             {keycloak.signIn(t, jwt.MapClaims{"resource_access": map[string]any{client: roles("viewer")}})},
		"another client's role":    {keycloak.signIn(t, jwt.MapClaims{"resource_access": map[string]any{"account": roles("editor")}})},
		"roles of another shape":   {keycloak.signIn(t, jwt.MapClaims{"realm_access": map[string]any{"roles": "editor"}})},
		"an expired one":           {keycloak.signIn(t, jwt.MapClaims{"exp": ago(40 * time.Second)})},
		"one that never expires":   {keycloak.signIn(t, jwt.MapClaims{"exp": nil})},
		"one not valid yet":        {keycloak.signIn(t, jwt.MapClaims{"nbf": ago(-time.Minute)})},
		"one issued later":         {keycloak.signIn(t, jwt.MapClaims{"iat": ago(-time.Minute)})},
		"another issuer's":         {keycloak.signIn(t, jwt.MapClaims{"iss": "https://auth.example.test/realms/another"})},
		"no issuer's":              {keycloak.signIn(t, jwt.MapClaims{"iss": nil})},
		"one for another audience": {keycloak.signIn(t, jwt.MapClaims{"aud": []string{"account"}, "azp": client})},
		"one for no audience":      {keycloak.signIn(t, jwt.MapClaims{"aud": nil})},
		"nobody's":                 {keycloak.signIn(t, jwt.MapClaims{"sub": nil})},
		"signed by another key": {"Cookie: access_token=" +
			signed(t, jwt.SigningMethodRS256, "first", secondKey(), keycloak.person(nil))},
		"signed by an unknown key": {"Cookie: access_token=" +
			signed(t, jwt.SigningMethodRS256, "second", secondKey(), keycloak.person(nil))},
		"of no key": {"Cookie: access_token=" +
			signed(t, jwt.SigningMethodRS256, "", firstKey(), keycloak.person(nil))},
		"unsigned": {"Cookie: access_token=" +
			signed(t, jwt.SigningMethodNone, "first", jwt.UnsafeAllowNoneSignatureType, keycloak.person(nil))},
		"signed with what is published": {"Cookie: access_token=" +
			signed(t, jwt.SigningMethodHS256, "first", firstKey().N.Bytes(), keycloak.person(nil))},
		"another's claims under a signature": {"Cookie: access_token=" + parts[0] + "." +
			strings.Split(keycloak.signIn(t, jwt.MapClaims{"sub": "another"}), ".")[1] + "." + parts[2]},
	} {
		t.Run(name, func(t *testing.T) {
			inner := *s
			inner.t = t
			turnedAway(t, &inner, headers...)
		})
	}
	if arrived := editor.Arrivals(); len(arrived) != 0 {
		t.Errorf("the editor got %+v", arrived)
	}
}

func TestWhoIsNotSignedInLearnsNothingOfTheFleet(t *testing.T) {
	s, _ := newCheckedStage(t)
	s.run(one, "", editorToken)
	s.controller.place(two, placed{name: "Example Two", state: "none"})
	for _, id := range []string{one, two, "example-absent", "NO-ID", "..%2Fusage"} {
		refused(t, s.ask("GET", "/code/"+id), http.StatusUnauthorized, signInPage)
	}
	s.reads()
}

func TestAWebSocketOpensFromPilotsOwnSiteAlone(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	editor := s.run(one, "", editorToken)
	cookie := keycloak.signIn(t, nil)
	own := upgrade(site)
	without := slices.DeleteFunc(slices.Clone(own), func(h string) bool { return strings.HasPrefix(h, "Origin:") })
	for name, headers := range map[string][]string{
		"another site":    upgrade("https://example.test"),
		"a sibling":       upgrade("https://other.example.test"),
		"a site below":    upgrade("https://a.pilot.example.test"),
		"another scheme":  upgrade("http://pilot.example.test"),
		"another port":    upgrade(site + ":8443"),
		"a longer name":   upgrade(site + ".example.org"),
		"an opaque one":   upgrade("null"),
		"an empty one":    upgrade(""),
		"none":            without,
		"two":             append(slices.Clone(own), "Origin: https://example.test"),
		"another upgrade": append(slices.Clone(without), "Upgrade: example"),
	} {
		if got := s.ask("GET", socketPath, append(headers, cookie)...); got.StatusCode != http.StatusUnauthorized ||
			got.body != "" {
			t.Errorf("%s: got %d %q", name, got.StatusCode, got.body)
		}
	}
	s.reads()
	if arrived := editor.Arrivals(); len(arrived) != 0 {
		t.Errorf("the editor got %+v", arrived)
	}
	// What is no WebSocket names its origin as it does today, or none.
	if got := s.ask("GET", "/code/"+one, cookie, "Origin: https://example.test"); got.StatusCode != http.StatusOK {
		t.Errorf("a request of another origin's: got %d", got.StatusCode)
	}
}

func TestAnOpenWebSocketIsNotCheckedAgain(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	cookie := keycloak.signIn(t, nil)
	_, value, _ := strings.Cut(cookie, ": ")
	socket, _ := dial(t, s, http.Header{"Cookie": {value}, "Origin": {site}})
	echoes(t, socket, "before")
	keycloak.publish()
	s.later(keysLife)
	refused(t, s.ask("GET", "/code/"+one, cookie), http.StatusUnauthorized, signInPage)
	echoes(t, socket, "after")
}

func TestTheLimitCoversTheCheck(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.proxy.limit = 1500 * time.Millisecond
	s.runAt(one, "", editorToken, http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		<-r.Context().Done()
	}))
	// It is asked twice, for where the keys are and for the keys.
	keycloak.answering(func(http.ResponseWriter, *http.Request) bool {
		time.Sleep(600 * time.Millisecond)
		return false
	})
	within(t, s, func() answer { return s.ask("GET", "/code/"+one, keycloak.signIn(t, nil)) })
}

func TestTheLogSaysWhyAndNothingOfTheSignIn(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	var cookies []string
	for _, changes := range []jwt.MapClaims{nil, {"exp": 1}, {"resource_access": nil}, {"iss": "example-issuer"}} {
		cookie := keycloak.signIn(t, changes)
		cookies = append(cookies, cookie)
		s.ask("GET", "/code/"+one, cookie)
		s.ask("GET", socketPath, append(upgrade("https://example.test"), cookie)...)
	}
	s.ask("GET", "/code/"+one, "Cookie: access_token=example-sign-in")
	log := s.log.String()
	for _, reason := range []string{"expired", `no role`, "issuer", "another origin", "malformed"} {
		if !strings.Contains(log, reason) {
			t.Errorf("%q is not in the log: %s", reason, log)
		}
	}
	secrets := []string{"example-sign-in", "example-subject"}
	for _, cookie := range cookies {
		secrets = append(secrets, strings.Split(strings.TrimPrefix(cookie, "Cookie: access_token="), ".")...)
	}
	for _, secret := range secrets {
		if strings.Contains(log, secret) {
			t.Errorf("%q is in the log: %s", secret, log)
		}
	}
}

// later is d passing for the proxy's keys.
func (s *stage) later(d time.Duration) {
	k := s.proxy.signIn.keys
	k.mu.Lock()
	defer k.mu.Unlock()
	k.readAt, k.askedAt = k.readAt.Add(-d), k.askedAt.Add(-d)
}

func (s *stage) answers(cookie string, status int) {
	s.t.Helper()
	if got := s.ask("GET", "/code/"+one, cookie); got.StatusCode != status {
		s.t.Errorf("got %d, want %d", got.StatusCode, status)
	}
}

func TestWithNoKeysOfKeycloaksEveryoneIsRefused(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	keycloak.silent()
	stop, ended := s.serveOn()
	cookie := keycloak.signIn(t, nil)
	if got := s.ask("GET", "/healthz"); got.StatusCode != http.StatusOK {
		t.Errorf("its health: got %d", got.StatusCode)
	}
	turnedAway(t, s, cookie)
	if got := s.ask("GET", "/healthz"); got.StatusCode != http.StatusOK {
		t.Errorf("its health after a refusal: got %d", got.StatusCode)
	}
	keycloak.answering(nil)
	s.later(keysPause)
	s.answers(cookie, http.StatusOK)
	stop()
	stopped(t, ended)
}

func TestAKeycloakNobodyIsAtRefusesEveryone(t *testing.T) {
	// Nothing listens on the discard port.
	s := newStageAgainst(t, "http://127.0.0.1:9/realms/example")
	keycloak := newKeycloak(t)
	turnedAway(t, s, keycloak.signIn(t, jwt.MapClaims{"iss": "http://127.0.0.1:9/realms/example"}))
}

func TestTheKeysStandWhileKeycloakDoesNotAnswer(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	cookie := keycloak.signIn(t, nil)
	s.answers(cookie, http.StatusOK)
	keycloak.silent()
	s.later(2 * keysLife)
	s.answers(cookie, http.StatusOK)
	if log := s.log.String(); strings.Count(log, "cannot read Keycloak's keys") != 1 {
		t.Errorf("the read that failed is not in the log once: %s", log)
	}
}

func TestANewKeyIsReadWhenATokenNamesIt(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	s.answers(keycloak.signIn(t, nil), http.StatusOK)
	keycloak.publish(asPublished("first", "sig", firstKey()), asPublished("second", "sig", secondKey()))
	s.later(keysPause)
	renewed := "Cookie: access_token=" + signed(t, jwt.SigningMethodRS256, "second", secondKey(), keycloak.person(nil))
	s.answers(renewed, http.StatusOK)
	s.answers(keycloak.signIn(t, nil), http.StatusOK)
	if reads := keycloak.reads(); reads != 2 {
		t.Errorf("Keycloak was asked %d times", reads)
	}
}

func TestAKeyKeycloakWithdrewIsDropped(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	cookie := keycloak.signIn(t, nil)
	s.answers(cookie, http.StatusOK)
	keycloak.publish(asPublished("second", "sig", secondKey()))
	s.later(keysLife)
	s.answers(cookie, http.StatusUnauthorized)
}

func TestAKeyForNoSignatureVerifiesNone(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	elliptic := map[string]string{"kid": "third", "kty": "EC", "use": "sig", "crv": "P-256", "x": "AA", "y": "AA"}
	keycloak.publish(asPublished("first", "enc", firstKey()), elliptic, asPublished("second", "sig", secondKey()))
	s.answers(keycloak.signIn(t, nil), http.StatusUnauthorized)
	s.answers("Cookie: access_token="+
		signed(t, jwt.SigningMethodRS256, "second", secondKey(), keycloak.person(nil)), http.StatusOK)
}

func TestKeycloakIsAskedOnceForManyRequests(t *testing.T) {
	s, keycloak := newCheckedStage(t)
	s.run(one, "", editorToken)
	keycloak.answering(func(http.ResponseWriter, *http.Request) bool {
		time.Sleep(50 * time.Millisecond)
		return false
	})
	cookie := keycloak.signIn(t, nil)
	var all sync.WaitGroup
	for range 20 {
		all.Go(func() { s.answers(cookie, http.StatusOK) })
	}
	all.Wait()
	for _, id := range []string{"made-up", "made-up-too", "third"} {
		s.answers("Cookie: access_token="+
			signed(t, jwt.SigningMethodRS256, id, secondKey(), keycloak.person(nil)), http.StatusUnauthorized)
	}
	if reads := keycloak.reads(); reads != 1 {
		t.Errorf("Keycloak was asked %d times", reads)
	}
}
