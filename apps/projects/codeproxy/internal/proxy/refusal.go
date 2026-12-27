package proxy

import (
	"html/template"
	"net/http"
	"strings"
)

// refusal is what the proxy answers itself where an editor cannot (F194.11).
// Each has a status of its own, whatever asked, by which a script tells them
// apart.
type refusal struct {
	status int
	// line is what a page load reads.
	line string
	// openPilot puts a link to Pilot's home after the line, which opens in the
	// whole window, out of a frame.
	openPilot bool
}

// notSignedIn is the answer to whoever the sign-in's check refuses.
var notSignedIn = refusal{
	status: http.StatusUnauthorized, line: "Sign in to Pilot to open VS Code.", openPilot: true,
}

func notInFleet(id string) refusal {
	return refusal{status: http.StatusNotFound, line: id + " is not in the fleet."}
}

func noAnswer(name string) refusal {
	return refusal{status: http.StatusGatewayTimeout, line: "VS Code in " + name + " does not answer."}
}

// linePage is a refusal's page, one line as the service worker's.
var linePage = template.Must(template.New("line").Parse(
	`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pilot</title>` +
		`<p style="font-family:system-ui;margin:40px">{{.Line}}` +
		`{{if .OpenPilot}} <a href="/" target="_top">Open Pilot</a>{{end}}</p>`))

// write answers with the refusal, the page only to a page load.
func (r refusal) write(w http.ResponseWriter, page bool) error {
	w.Header().Set("Cache-Control", "no-store")
	if !page {
		w.WriteHeader(r.status)
		return nil
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.WriteHeader(r.status)
	return linePage.Execute(w, map[string]any{"Line": r.line, "OpenPilot": r.openPilot})
}

// isPageLoad says whether the browser loads a page with r, a frame's among
// them. A browser that sends no Sec-Fetch-Mode, as to an http address, asks
// for a page by what it accepts.
func isPageLoad(r *http.Request) bool {
	if mode := r.Header.Get("Sec-Fetch-Mode"); mode != "" {
		return mode == "navigate"
	}
	return r.Method == http.MethodGet && r.Header.Get("Upgrade") == "" &&
		strings.Contains(r.Header.Get("Accept"), "text/html")
}
