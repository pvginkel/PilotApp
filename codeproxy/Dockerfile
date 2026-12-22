# The pilot-codeproxy image: the editors' proxy, one static binary on scratch.

# The Go the proxy's tests run on, here (`cexec go`) and in the Jenkinsfile's `Test codeproxy`.
FROM registry:5000/kube-coder-go-toolchain:latest AS build

WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . ./
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/pilot-codeproxy ./cmd/pilot-codeproxy

FROM scratch

# The proxy speaks TLS to Keycloak, whose certificate a public CA signs, and to its stage's
# controller, whose certificate the homelab step-ca signs. The builder's bundle carries both roots:
# its base, kube-coder-dev-base, merges the homelab root into the system bundle copied here.
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=build /out/pilot-codeproxy /pilot-codeproxy

# PORT's default.
EXPOSE 3504

# A number: scratch holds no user to name, and a pod's runAsNonRoot admits no name. The proxy writes
# no file.
USER 65532:65532

ENTRYPOINT ["/pilot-codeproxy"]
