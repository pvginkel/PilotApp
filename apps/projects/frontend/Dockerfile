# The image of today's app's page, pilot-ui: NGINX, which serves the frontend's build under
# /ui/projects/ and passes the API and the editors on. Its build context is the repository's
# root, not this folder, since the frontend takes libraries of the top-level libs/ and of
# other apps'. Each has a COPY here and its lines in Dockerfile.dockerignore.

# The build image (DockerImages, modern-app-frontend-build) carries Node, curl
# and corepack; corepack runs the pnpm that package.json's packageManager names.
FROM registry:5000/modern-app-frontend-build AS build

# The Jenkins build cache; pass --build-arg BUILD_CACHE_URL=... if it moves.
ARG BUILD_CACHE_URL

# The frontend's place in the repository, so that the path to a library in its
# package.json and its lock leads to the same place here.
WORKDIR /src/apps/projects/frontend

# The libraries, which the install copies into node_modules
COPY libs/react/pilot-ui /src/libs/react/pilot-ui
COPY apps/agents/libs/ui /src/apps/agents/libs/ui
COPY apps/core/libs/frame /src/apps/core/libs/frame

# Copy package files for dependency caching
COPY apps/projects/frontend/package.json apps/projects/frontend/pnpm-lock.yaml ./

# Restore the pnpm store from the build cache, keyed on the lockfile (the CI
# suite run uploads it after a miss; a miss only costs time), then install.
RUN STORE="$(pnpm store path)" && mkdir -p "$STORE" && \
    { curl -sSf "${BUILD_CACHE_URL:-http://build-cache.jenkins-prd.svc.cluster.local}/pnpm-$(sha256sum pnpm-lock.yaml | cut -d' ' -f1).tgz" \
        | tar -xzf - -C "$STORE" || echo "No pnpm store in the build cache"; } && \
    pnpm install --frozen-lockfile

# The backend's cached OpenAPI documents, which the frontend's openapi-cache links to
COPY apps/projects/backend/openapi-cache /src/apps/projects/backend/openapi-cache

# Copy source code and configuration files
COPY apps/projects/frontend ./

# Build the application (uses cached schema)
RUN pnpm build

# Production stage with NGINX
FROM nginx:alpine AS production

# Copy custom NGINX configuration and proxy snippet
COPY apps/projects/frontend/nginx.conf /etc/nginx/nginx.conf
RUN mkdir -p /etc/nginx/snippets
COPY apps/projects/frontend/snippets/proxy.conf /etc/nginx/snippets/proxy.conf

# Copy built static assets from build stage, to where the page's address leads
COPY --from=build /src/apps/projects/frontend/dist /usr/share/nginx/html/ui/projects

# Expose port 3500
EXPOSE 3500

# Start NGINX
CMD ["nginx", "-g", "daemon off;"]
