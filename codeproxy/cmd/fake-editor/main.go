// Command fake-editor stands in for the editors of a fake controller's
// environments, KubeCoder's gate in front, for the dev stack and the browser
// suite. PORT is where it listens, on localhost alone, and FAKE_EDITOR_TOKEN
// the token its gate admits, which the fake controller is told with the
// address. It ships in no image.
package main

import (
	"cmp"
	"context"
	"log"
	"net"
	"net/http"
	"os"
	"time"

	"github.com/pvginkel/PilotApp/codeproxy/internal/fakeeditor"
)

func main() {
	token := os.Getenv("FAKE_EDITOR_TOKEN")
	if token == "" {
		log.Fatal("FAKE_EDITOR_TOKEN is not set")
	}
	address := net.JoinHostPort("127.0.0.1", cmp.Or(os.Getenv("PORT"), "3505"))
	listener, err := (&net.ListenConfig{}).Listen(context.Background(), "tcp", address)
	if err != nil {
		log.Fatal(err)
	}
	log.Printf("the fake editor is at %s", address)
	server := &http.Server{Handler: fakeeditor.New(token), ReadHeaderTimeout: 30 * time.Second}
	log.Fatal(server.Serve(listener))
}
