FROM node:22-alpine AS builder
WORKDIR /app
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY index.html ./
COPY src ./src
RUN npm run build
FROM nginx:1.27-alpine
ENV NGINX_ENVSUBST_FILTER=^AMIR_MANUAL_ENTRY_TOKEN$
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=builder /app/dist /usr/share/nginx/html
