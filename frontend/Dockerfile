# Enoch frontend: built with Vite, served by nginx. Built from the repository root.
FROM node:24-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Public setting, compiled into the page: where the browser finds the API.
ARG VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
# Readable by nginx whatever the host's file permissions were (e.g. owner-only).
COPY --from=build --chmod=755 /app/dist /usr/share/nginx/html
EXPOSE 80
