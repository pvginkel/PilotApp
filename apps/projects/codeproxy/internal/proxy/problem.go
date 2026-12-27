package proxy

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"mime"
	"net/http"
)

// problemLimit bounds what is read of an answer to find its problem's type.
const problemLimit = 64 << 10

// The types of the gate's own problems. VS Code answers nothing in
// application/problem+json.
const (
	tokenRefused      = "editor-token-refused"
	editorUnreachable = "editor-unreachable"
)

// gateProblem is the type of the gate's own problem answer is, "" for an
// answer of the editor's. The body is left to be read whole.
func gateProblem(answer *http.Response) (string, error) {
	if answer.Request.Method == http.MethodHead && isProblem(answer) {
		// It has no body to name its type.
		switch answer.StatusCode {
		case http.StatusUnauthorized:
			return tokenRefused, nil
		case http.StatusBadGateway:
			return editorUnreachable, nil
		}
	}
	return problemType(answer)
}

// problemType is the type of the problem response carries, as KubeCoder's
// controller and its editors' gate give theirs, in application/problem+json;
// "" for any other answer. The body is left to be read whole.
func problemType(response *http.Response) (string, error) {
	if !isProblem(response) {
		return "", nil
	}
	start, err := io.ReadAll(io.LimitReader(response.Body, problemLimit))
	if err != nil {
		return "", fmt.Errorf("cannot read a problem: %w", err)
	}
	response.Body = struct {
		io.Reader
		io.Closer
	}{io.MultiReader(bytes.NewReader(start), response.Body), response.Body}
	var problem struct {
		Type string `json:"type"`
	}
	if json.Unmarshal(start, &problem) != nil {
		return "", nil
	}
	return problem.Type, nil
}

func isProblem(response *http.Response) bool {
	mediaType, _, _ := mime.ParseMediaType(response.Header.Get("Content-Type"))
	return mediaType == "application/problem+json"
}
