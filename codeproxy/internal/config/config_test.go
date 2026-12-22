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

func TestFromEnvReadsTheBackendsNames(t *testing.T) {
	cfg, err := FromEnv(lookup(map[string]string{
		"CONTROLLER_URL":     "https://controller.example.test/base/",
		"CONTROLLER_TOKEN":   "example-credential",
		"CONTROLLER_CA_FILE": "/etc/example/ca.pem",
		"PORT":               "4504",
	}))
	want := Config{
		ControllerURL:    "https://controller.example.test/base",
		ControllerToken:  "example-credential",
		ControllerCAFile: "/etc/example/ca.pem",
		Port:             4504,
	}
	if err != nil || cfg != want {
		t.Fatalf("got %+v, %v, want %+v", cfg, err, want)
	}
}

func TestFromEnvListensOn3504AndTrustsTheSystemsCAs(t *testing.T) {
	cfg, err := FromEnv(lookup(map[string]string{
		"CONTROLLER_URL": "http://controller.example.test", "CONTROLLER_TOKEN": "example-credential",
	}))
	if err != nil || cfg.Port != 3504 || cfg.ControllerCAFile != "" {
		t.Fatalf("got %+v, %v", cfg, err)
	}
}

func TestFromEnvNamesEveryProblem(t *testing.T) {
	_, err := FromEnv(lookup(map[string]string{"PORT": "70000"}))
	if err == nil {
		t.Fatal("no error")
	}
	for _, name := range []string{"CONTROLLER_URL", "CONTROLLER_TOKEN", "PORT"} {
		if !strings.Contains(err.Error(), name) {
			t.Errorf("%q does not name %s", err, name)
		}
	}
}

func TestFromEnvRefusesWhatIsNoPort(t *testing.T) {
	for _, port := range []string{"0", "-1", "65536", "http"} {
		_, err := FromEnv(lookup(map[string]string{
			"CONTROLLER_URL": "http://controller.example.test", "CONTROLLER_TOKEN": "example-credential", "PORT": port,
		}))
		if err == nil || !strings.Contains(err.Error(), "PORT") {
			t.Errorf("%q: got %v", port, err)
		}
	}
}

func TestFromEnvRefusesAControllerURLThatTakesNoPath(t *testing.T) {
	for _, value := range []string{
		"controller.example.test", "ftp://controller.example.test", "https://", "https://controller.example.test/?a=1",
		"https://controller.example.test/#a", "https://someone:secret@controller.example.test", "https://a b/%zz",
	} {
		_, err := FromEnv(lookup(map[string]string{"CONTROLLER_URL": value, "CONTROLLER_TOKEN": "example-credential"}))
		if err == nil || !strings.Contains(err.Error(), "CONTROLLER_URL") {
			t.Errorf("%q: got %v", value, err)
		}
		if err != nil && strings.Contains(err.Error(), "someone:secret") {
			t.Errorf("%q gives the password away", err)
		}
	}
}
