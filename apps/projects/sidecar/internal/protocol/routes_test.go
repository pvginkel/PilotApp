package protocol

import (
	"context"
	"encoding/json"
	"net/http"
	"os"
	"strings"
	"testing"
)

// description reads the paths of the backend's committed description of its
// API, each with its methods, in lower case.
func description(t *testing.T) map[string]map[string]any {
	t.Helper()
	// The path is not made clean: go test runs a test again for a change of a
	// file it read only where the name it read it by begins with the module's
	// folder, and answers from its cache for any other.
	folder, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	content, err := os.ReadFile(folder + "/../../../backend/openapi-cache/openapi.json")
	if err != nil {
		t.Fatal(err)
	}
	var document struct {
		Paths map[string]map[string]any `json:"paths"`
	}
	if err := json.Unmarshal(content, &document); err != nil {
		t.Fatal(err)
	}
	return document.Paths
}

func TestEachCallIsToARouteOfTheBackends(t *testing.T) {
	client, requests := serve(t, answerWith(http.StatusNotFound, nil, ""))
	ctx := context.Background()
	routes := description(t)
	for name, call := range map[string]func() error{
		"Put":      func() error { _, err := client.Put(ctx, "a.md", nil, "", ""); return err },
		"Get":      func() error { _, err := client.Get(ctx, "a.md"); return err },
		"Manifest": func() error { _, err := client.Manifest(ctx, nil, nil); return err },
		"Events":   func() error { _, err := client.Events(ctx); return err },
		"Check":    func() error { _, err := client.Check(ctx, "proj", 0); return err },
	} {
		if err := call(); err == nil {
			t.Errorf("%s: no error for a 404", name)
		}
		request := (<-requests).request
		path := request.URL.Path
		if folder, isFile := strings.CutSuffix(path, "/a.md"); isFile {
			path = folder + "/{path}"
		}
		if _, served := routes[path][strings.ToLower(request.Method)]; !served {
			t.Errorf("%s: the backend has no route for %s %s", name, request.Method, path)
		}
	}
}
