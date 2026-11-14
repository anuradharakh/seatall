# The web app (Expo, exported as static files) behind nginx. Build from this folder; the API's public address is baked into the
# bundle at build time, so it is a build argument and the build fails without it:
#   docker build --build-arg EXPO_PUBLIC_API_BASE_URL=https://<api-url> -t seatall-web apps/mobile
# Cloud Run sends traffic to port 8080 (the unprivileged nginx image listens there and runs as a non-root user).
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG EXPO_PUBLIC_API_BASE_URL
RUN test -n "$EXPO_PUBLIC_API_BASE_URL" || (echo "EXPO_PUBLIC_API_BASE_URL build argument is required" && exit 1)
ENV EXPO_PUBLIC_API_BASE_URL=$EXPO_PUBLIC_API_BASE_URL CI=1
RUN npx expo export --platform web --output-dir dist

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
