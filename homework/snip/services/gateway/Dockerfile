# gateway: nginx with a templated configuration.
FROM nginx:latest

COPY templates /etc/nginx/templates

# Defaults for Docker Compose. The service names must match your compose file.
ENV DNS_RESOLVER=127.0.0.11 \
    WEB_UPSTREAM=web:80 \
    LINKS_UPSTREAM=links:8000 \
    REDIRECT_UPSTREAM=redirect:8000 \
    ANALYTICS_UPSTREAM=analytics:8000
