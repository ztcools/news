"""第三方凭据的对称加密。

场景：后台会存入 LLM 网关 API Key、X API Bearer Token 等高价值凭据。
明文入库不可接受——数据库备份、误导出、只读账号都会造成泄漏。

方案：Fernet（AES-128-CBC + HMAC-SHA256），密钥由 SECRET_KEY 经
HKDF-SHA256 派生。选 Fernet 是因为它自带版本头与时间戳、抗篡改，
且是 cryptography 官方推荐的「不需要你懂密码学」的封装。

注意：SECRET_KEY 一旦更换，所有已存密文都无法解密（这是设计意图，
不是缺陷）。轮换 SECRET_KEY 后需要在后台重新填写各处 Key。
"""

from __future__ import annotations

import base64
import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings

logger = logging.getLogger(__name__)

_ENCRYPTED_PREFIX = "enc:v1:"


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"frontier.credential.v1",
        info=b"fernet-key",
    ).derive(settings.secret_key.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(plaintext: str | None) -> str | None:
    """加密。空值原样返回，便于「留空表示不修改」的语义。"""
    if not plaintext:
        return None
    if plaintext.startswith(_ENCRYPTED_PREFIX):
        return plaintext  # 已是密文，幂等
    return _ENCRYPTED_PREFIX + _fernet().encrypt(plaintext.encode("utf-8")).decode()


def decrypt_secret(ciphertext: str | None) -> str | None:
    """解密。失败返回 None 而不抛异常——单条凭据损坏不应让整个流水线崩掉，
    由调用方按「此 Agent 不可用」处理并在后台显示错误。"""
    if not ciphertext:
        return None
    if not ciphertext.startswith(_ENCRYPTED_PREFIX):
        # 兼容历史明文数据：直接返回，下次保存时会自动升级为密文
        return ciphertext
    raw = ciphertext[len(_ENCRYPTED_PREFIX) :]
    try:
        return _fernet().decrypt(raw.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        logger.error("凭据解密失败：SECRET_KEY 可能已轮换，请在后台重新填写该 Key")
        return None


def mask_secret(plaintext: str | None) -> str:
    """给前端看的脱敏形式。绝不把完整 Key 回传给浏览器。"""
    if not plaintext:
        return ""
    if len(plaintext) <= 10:
        return "•" * len(plaintext)
    return f"{plaintext[:4]}{'•' * 8}{plaintext[-4:]}"


def mask_encrypted(ciphertext: str | None) -> str:
    return mask_secret(decrypt_secret(ciphertext))
