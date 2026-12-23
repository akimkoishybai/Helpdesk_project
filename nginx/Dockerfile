FROM nginx:1.27-alpine

RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx/nginx.conf /etc/nginx/conf.d/helpdesk.conf
COPY app/static /usr/share/nginx/html/static

EXPOSE 80
