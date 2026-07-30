FROM nginx:1.27-alpine

# brotli 模块（Alpine 官方仓库提供），静态资源额外省 ~15% 带宽
RUN apk add --no-cache nginx-mod-http-brotli tzdata \
    && ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime

COPY nginx.conf /etc/nginx/nginx.conf
COPY conf.d/ /etc/nginx/conf.d/

RUN mkdir -p /var/cache/nginx/media /var/www/media

STOPSIGNAL SIGQUIT
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
