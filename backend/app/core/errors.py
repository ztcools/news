"""统一错误模型与异常处理器。

对外契约：所有非 2xx 响应体形如
    {"error": {"code": "not_found", "message": "文章不存在", "detail": {...}}}
前端只认这一种形状，不需要为每个接口写分支。
"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """业务异常基类。业务代码只抛这个族，不直接抛 HTTPException。"""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"
    message = "请求无效"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        detail: dict | None = None,
        status_code: int | None = None,
    ) -> None:
        self.message = message or self.message
        self.code = code or self.code
        self.detail = detail or {}
        if status_code:
            self.status_code = status_code
        super().__init__(self.message)


class BadRequest(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"
    message = "请求参数有误"


class Unauthorized(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"
    message = "请先登录"


class Forbidden(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"
    message = "没有权限执行此操作"


class NotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    message = "资源不存在"


class Conflict(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    message = "资源已存在或状态冲突"


class TooManyRequests(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_requests"
    message = "操作过于频繁，请稍后再试"


class ServiceUnavailable(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"
    message = "依赖服务暂时不可用"


class LLMNotConfigured(AppError):
    """未配置任何可用 LLM 网关时抛出，前端据此引导去后台填 Key。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "llm_not_configured"
    message = "尚未配置可用的 AI 网关，请先在后台「Agent 配置」中填写"


def _body(code: str, message: str, detail: dict | None = None) -> dict:
    payload: dict = {"error": {"code": code, "message": message}}
    if detail:
        payload["error"]["detail"] = detail
    return payload


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(exc.code, exc.message, exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 把 pydantic 的错误压成「字段 → 说明」，前端可直接贴到表单项下面
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
            fields[".".join(loc) or "_"] = err.get("msg", "取值不合法")
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_body("validation_error", "提交内容有误", {"fields": fields}),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(mapping.get(exc.status_code, "http_error"), str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("数据库约束冲突：%s", exc.orig)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_body("conflict", "数据已存在或违反约束"),
        )

    @app.exception_handler(SQLAlchemyError)
    async def _db_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        trace_id = uuid.uuid4().hex[:12]
        logger.exception("数据库错误 trace=%s", trace_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_body("database_error", "数据服务暂时不可用", {"trace_id": trace_id}),
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        # 兜底：绝不把堆栈或内部信息回给客户端，只给可追溯的 trace_id
        trace_id = uuid.uuid4().hex[:12]
        logger.exception("未处理异常 trace=%s", trace_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_body("internal_error", "服务内部错误", {"trace_id": trace_id}),
        )
