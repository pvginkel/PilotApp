# The image of Core's page server, pilot-core-ui: NGINX with the frontend's build, the shell,
# which answers Pilot's address, and which passes on what is another app's and Core's own API.
# Its build context is the repository's root, not this folder, since the frontend takes libraries
# of the top-level libs/, Core's own and Agents'. Each has a COPY here and its lines in
# Dockerfile.dockerignore.

# The build image (DockerImages, modern-app-frontend-build) carries Node, curl
# and corepack; corepack runs the pnpm that package.json's packageManager names.
FROM registry:5000/modern-app-frontend-build AS build

# The Jenkins build cache; pass --build-arg BUILD_CACHE_URL=... if it moves.
ARG BUILD_CACHE_URL

# The frontend's place in the repository, so that the path to a library in its
# package.json and its lock leads to the same place here.
WORKDIR /src/apps/core/frontend

# The libraries, which the install copies into node_modules
COPY libs/react/pilot-ui /src/libs/react/pilot-ui
COPY apps/core/libs/frame /src/apps/core/libs/frame
COPY apps/agents/libs/ui /src/apps/agents/libs/ui

# Copy package files for dependency caching
COPY apps/core/frontend/package.json apps/core/frontend/pnpm-lock.yaml ./

# Restore the pnpm store from the build cache, keyed on the lockfile (the CI
# suite run uploads it after a miss; a miss only costs time), then install.
RUN STORE="$(pnpm store path)" && mkdir -p "$STORE" && \
    { curl -sSf "${BUILD_CACHE_URL:-http://build-cache.jenkins-prd.svc.cluster.local}/pnpm-$(sha256sum pnpm-lock.yaml | cut -d' ' -f1).tgz" \
        | tar -xzf - -C "$STORE" || echo "No pnpm store in the build cache"; } && \
    pnpm install --frozen-lockfile

# The backend's cached OpenAPI documents, which the frontend's openapi-cache links to
COPY apps/core/backend/openapi-cache /src/apps/core/backend/openapi-cache

# Copy source code and configuration files
COPY apps/core/frontend ./

# Build the application (uses cached schema)
RUN pnpm build

# Production stage with NGINX
FROM nginx:alpine AS production

# Copy custom NGINX configuration, its snippets and the routes to other apps
COPY apps/core/frontend/nginx.conf /etc/nginx/nginx.conf
COPY apps/core/frontend/snippets /etc/nginx/snippets
COPY apps/core/frontend/other-apps /etc/nginx/other-apps

# Copy built static assets from build stage
COPY --from=build /src/apps/core/frontend/dist /usr/share/nginx/html

EXPOSE 3520

# Start NGINX
CMD ["nginx", "-g", "daemon off;"]
