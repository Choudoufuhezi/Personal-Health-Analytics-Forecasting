FROM node:22-bookworm-slim AS build
WORKDIR /project/apps/frontend
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY --from=design tokens.css /project/design-system/trajectory/tokens.css
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
RUN npm test && npm run build

FROM nginx:stable-alpine
ENV DASHBOARD_HOSTS="localhost 127.0.0.1"
ENV NGINX_ENVSUBST_FILTER="^DASHBOARD_HOSTS$"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /project/apps/frontend/dist /usr/share/nginx/html
