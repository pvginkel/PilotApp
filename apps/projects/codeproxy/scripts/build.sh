#!/bin/sh
# Builds the proxy and the fake editor into codeproxy/bin/, for the dev stack and
# the browser suite, which run them where there is no Go: `cexec go
# apps/projects/codeproxy/scripts/build.sh` here, the golang container in the Jenkinsfile. No
# image takes them. The last build's go first, so that a program that does not
# build is missing, never an old one.
set -eu

cd "$(dirname "$0")/.."
rm -rf bin
# Static, for the containers they run in. No commit stamped in: git refuses a
# checkout another user owns, as CI's is to the golang container's root.
CGO_ENABLED=0 go build -buildvcs=false -o bin/ ./cmd/...
