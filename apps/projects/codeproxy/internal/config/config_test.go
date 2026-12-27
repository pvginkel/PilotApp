package config

import (
	"strings"
	"testing"
)

func lookup(vars map[string]string) func(string) (string, bool) {
	return func(name string) (string, bool) {
		value, ok := vars[name]
		return value, ok
	}
}

// complete is every variable a stage sets, with changes made to it; a value of
// "" leaves the variable out.
func complete(changes map[string]string) func(string) (string, bool) {
	vars := map[string]string{
		"CONTROLLER_URL": "http://controller.example.test", "CONTROLLER_TOKEN": "example-credential",
		"OIDC_ISSUER_URL": "https://auth.example.test/realms/example", "OIDC_CLIENT_ID": "example-client",
		"BASEURL": "https://pilot.example.test", "EXTENSIONS_KEY_SECRET": "example-key-secret",
	}
	for name, value := range changes {
		vars[name] = value
		if value == "" {
			delete(vars, name)
		}
	}
	return lookup(vars)
}

func TestFromEnvReadsTheBackendsNames(t *testing.T) {
	cfg, err := FromEnv(complete(map[string]string{
		"CONTROLLER_URL":     "https://controller.example.test/base/",
		"CONTROLLER_CA_FILE": "/etc/example/ca.pem",
		"OIDC_ENABLED":       "true",
		"PORT":               "4504",
	}))
	want := Config{
		ControllerURL:    "https://controller.example.test/base",
		ControllerToken:  "example-credential",
		ControllerCAFile: "/etc/example/ca.pem",
		IssuerURL:        "https://auth.example.test/realms/example",
		ClientID:         "example-client",
		SiteURL:          "https://pilot.example.test",
		KeySecret:        "example-key-secret",
		Port:             4504,
	}
	if err != nil || cfg != want {
		t.Fatalf("got %+v, %v, want %+v", cfg, err, want)
	}
}

func TestFromEnvListensOn3504AndTrustsTheSystemsCAs(t *testing.T) {
	cfg, err := FromEnv(complete(nil))
	if err != nil || cfg.Port != 3504 || cfg.ControllerCAFile != "" {
		t.Fatalf("got %+v, %v", cfg, err)
	}
}

func TestFromEnvChecksTheSignInUnlessToldNotTo(t *testing.T) {
	for value, off := range map[string]bool{
		"": false, "true": false, "True": false, "1": false, "false": true, "False": true, "0": true,
	} {
		cfg, err := FromEnv(complete(map[string]string{"OIDC_ENABLED": value}))
		if err != nil || cfg.SignInOff != off {
			t.Errorf("%q: got off=%t, %v", value, cfg.SignInOff, err)
		}
	}
}

func TestFromEnvNeedsTheSignInsSettingsWhereItIsChecked(t *testing.T) {
	names := []string{"OIDC_ISSUER_URL", "OIDC_CLIENT_ID", "BASEURL"}
	for _, enabled := range []string{"", "true", "off?"} {
		for _, name := range names {
			_, err := FromEnv(complete(map[string]string{"OIDC_ENABLED": enabled, name: ""}))
			if err == nil || !strings.Contains(err.Error(), name) {
				t.Errorf("OIDC_ENABLED %q without %s: got %v", enabled, name, err)
			}
		}
	}
	off := map[string]string{"OIDC_ENABLED": "false"}
	for _, name := range names {
		off[name] = ""
	}
	if _, err := FromEnv(complete(off)); err != nil {
		t.Errorf("with the sign-in off: got %v", err)
	}
}

func TestFromEnvNamesEveryProblem(t *testing.T) {
	_, err := FromEnv(lookup(map[string]string{"PORT": "70000", "OIDC_ENABLED": "off?"}))
	if err == nil {
		t.Fatal("no error")
	}
	for _, name := range []string{
		"CONTROLLER_URL", "CONTROLLER_TOKEN", "OIDC_ENABLED", "OIDC_ISSUER_URL", "OIDC_CLIENT_ID", "BASEURL",
		"EXTENSIONS_KEY_SECRET", "PORT",
	} {
		if !strings.Contains(err.Error(), name) {
			t.Errorf("%q does not name %s", err, name)
		}
	}
}

func TestFromEnvRefusesWhatIsNoPort(t *testing.T) {
	for _, port := range []string{"0", "-1", "65536", "http"} {
		_, err := FromEnv(complete(map[string]string{"PORT": port}))
		if err == nil || !strings.Contains(err.Error(), "PORT") {
			t.Errorf("%q: got %v", port, err)
		}
	}
}

func TestFromEnvRefusesAURLThatTakesNoPath(t *testing.T) {
	for _, name := range []string{"CONTROLLER_URL", "OIDC_ISSUER_URL", "BASEURL"} {
		for _, value := range []string{
			"controller.example.test", "ftp://controller.example.test", "https://", "https://controller.example.test/?a=1",
			"https://controller.example.test/#a", "https://someone:secret@controller.example.test", "https://a b/%zz",
		} {
			_, err := FromEnv(complete(map[string]string{name: value}))
			if err == nil || !strings.Contains(err.Error(), name) {
				t.Errorf("%s %q: got %v", name, value, err)
			}
			if err != nil && strings.Contains(err.Error(), "someone:secret") {
				t.Errorf("%q gives the password away", err)
			}
		}
	}
}
