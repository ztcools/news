# ==============================================================================
# Frontier · 常用运维命令
# ==============================================================================

COMPOSE_DEV  := docker compose
COMPOSE_PROD := docker compose -f docker-compose.yml

.DEFAULT_GOAL := help
.PHONY: help dev prod down logs ps build migrate revision shell-db shell-api \
        seed run-pipeline backup restore reset fmt check

help: ## 显示所有可用命令
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

dev: ## 本地开发启动（热重载，前端 :3000 后端 :8000 站点 :80）
	$(COMPOSE_DEV) up -d --build
	@echo "→ 站点 http://localhost:$${HTTP_PORT:-80}   后台 http://localhost:$${HTTP_PORT:-80}/admin"

prod: ## 生产部署（不加载 override）
	$(COMPOSE_PROD) up -d --build

down: ## 停止所有服务（保留数据卷）
	$(COMPOSE_DEV) down

logs: ## 跟踪日志，用法：make logs [S=backend]
	$(COMPOSE_DEV) logs -f --tail=200 $(S)

ps: ## 查看服务与资源占用
	$(COMPOSE_DEV) ps
	@docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"

build: ## 仅重建镜像
	$(COMPOSE_DEV) build

migrate: ## 执行数据库迁移到最新版本
	$(COMPOSE_DEV) exec backend alembic upgrade head

revision: ## 生成迁移脚本，用法：make revision M="描述"
	$(COMPOSE_DEV) exec backend alembic revision --autogenerate -m "$(M)"

seed: ## 重新灌入种子数据（公司 / 数据源 / 默认设置，幂等）
	$(COMPOSE_DEV) exec backend python -m app.services.seed

run-pipeline: ## 手动跑一轮完整流水线（采集→甄别→聚类→撰稿→发布）
	$(COMPOSE_DEV) exec worker python -m app.pipeline.runner

shell-db: ## 进入 psql
	$(COMPOSE_DEV) exec postgres psql -U $${POSTGRES_USER:-frontier} -d $${POSTGRES_DB:-frontier}

shell-api: ## 进入后端容器
	$(COMPOSE_DEV) exec backend sh

backup: ## 备份数据库到 ./backups/
	@mkdir -p backups
	$(COMPOSE_DEV) exec -T postgres pg_dump -U $${POSTGRES_USER:-frontier} \
		-d $${POSTGRES_DB:-frontier} --clean --if-exists \
		| gzip > backups/frontier-$$(date +%Y%m%d-%H%M%S).sql.gz
	@ls -lh backups | tail -3

restore: ## 从备份恢复，用法：make restore F=backups/xxx.sql.gz
	gunzip -c $(F) | $(COMPOSE_DEV) exec -T postgres psql -U $${POSTGRES_USER:-frontier} -d $${POSTGRES_DB:-frontier}

reset: ## 【危险】销毁所有数据卷并重建
	@printf "将删除全部数据库与缓存数据，确认？[y/N] " && read a && [ "$$a" = "y" ]
	$(COMPOSE_DEV) down -v
	$(COMPOSE_DEV) up -d --build

check: ## 配置体检：校验 compose 与 nginx 语法
	$(COMPOSE_PROD) config -q && echo "compose OK"
	$(COMPOSE_DEV) exec nginx nginx -t
