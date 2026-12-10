# syntax=docker/dockerfile:1
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

# Development: Vite dev server with hot reload (used by docker compose).
FROM deps AS dev
COPY --chown=node:node . .
# Vite writes its cache and a config timestamp file; nothing else needs to be writable.
RUN mkdir -p node_modules/.vite && chown node:node /app && chown -R node:node node_modules/.vite
USER node
EXPOSE 5173
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "5173"]

FROM deps AS build
COPY . .
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
# Public site origin for canonical URLs and sitemap.xml; leave empty until there is a domain.
ARG SITE_URL=""
ENV SITE_URL=$SITE_URL
RUN npm run build && npm run check:currency     && find dist -name "*.map" -delete

# Production: static files behind nginx (non-root).
# Mainline (nginx's recommended line; it gets fixes first. 1.27 is no longer rebuilt),
# plus Alpine fixes published since the image was built. Runs as the unprivileged user.
FROM nginxinc/nginx-unprivileged:mainline-alpine AS prod
USER root
RUN apk upgrade --no-cache
USER 101
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
