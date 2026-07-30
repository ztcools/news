# 反代公共头部与超时。故意用 .inc 后缀：避免被 http 块的 conf.d/*.conf 通配加载。
proxy_set_header Host              $host;
proxy_set_header X-Real-IP         $remote_addr;
proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Forwarded-Host  $host;

proxy_connect_timeout 5s;
proxy_send_timeout    60s;
proxy_read_timeout    60s;

proxy_buffering    on;
proxy_buffers      8 16k;
proxy_buffer_size  16k;

proxy_next_upstream error timeout http_502 http_503 http_504;
