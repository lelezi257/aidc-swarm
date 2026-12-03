# Copyright (c) Huawei Technologies Co., Ltd. 2025. All rights reserved.

"""CircuitBreakerRail - Agent 循环检测断路器.

检测类型:
  - generic_repeat:      相同工具+参数重复 (WARNING≥10)
  - unknown_tool_repeat: 错误工具连续调用 (CRITICAL≥10)
  - global_breaker:      工具无进展兜底中断 (CRITICAL≥30)
  - ping_pong:           两工具交替循环，尾部无进展轮次 (WARNING≥10, CRITICAL≥20)
"""
from __future__ import annotations
import json
import re
from typing import Any
from openjiuwen.core.single_agent.rail.base import AgentCallbackContext, InvokeInputs
class ToolResultErrorDetector:
    """从工具返回结果的结构化字段推断是否发生错误。

    支持 ToolOutput / dict / JSON 字符串 / repr 字符串归一化后判定。
    当前与 CircuitBreakerRail 同文件维护；其他模块可直接 import 复用::

        from aidc_swarm.host.support.agents.harness.common.rails.execution_guard.circuit_breaker_rail import (
            ToolResultErrorDetector,
        )
    """

    _ERROR_STATUSES = frozenset({"error", "failed", "failure"})
    _EXIT_KEYS = ("exit_code", "exitCode", "returncode", "return_code")
    _REPR_SUCCESS_FALSE = re.compile(r"^success\s*=\s*False\b", re.IGNORECASE)
    _REPR_SUCCESS_TRUE = re.compile(r"^success\s*=\s*True\b", re.IGNORECASE)

    # 裸字符串失败标记：部分工具无法通过结构化 success 字段表达失败，只能在
    # 没有产出结构化结果的路径上返回纯文本。只有当某个前缀是失败结果独有、
    # 成功输出绝不会以其开头时才能加入（契约见
    # tests/unit_tests/agentserver/rails/test_tool_result_error_detector.py）。
    #
    # ``[ERROR]:`` 是项目内工具失败的通用约定（见
    # jiuwenswarm/agents/harness/common/tools/ 下的 search / image / audio /
    # video / pdf / web_fetch 等模块）。这些工具成功时本就返回纯文本 —— 结果
    # 列表、转写、模型回答 —— 失败时没有结构化字段可用，只能靠该前缀表达。
    #
    # 功能特定的标记不应写死在这个通用探测器里 —— 类文档已声明它可被其他模块
    # 直接复用，而各调用方对误判/漏判的容忍度并不相同，一个错误的前缀会同时
    # 影响所有调用方。功能模块改用 register_plain_error_prefix 注册自己的
    # 标记，无需改动本文件。
    _PLAIN_ERROR_PREFIXES = ("[ERROR]:",)
    _extra_plain_error_prefixes: set[str] = set()

    @classmethod
    def register_plain_error_prefix(cls, prefix: str) -> None:
        """为"失败即裸字符串"的工具注册一个专属前缀，无需改动本文件。

        前缀必须是失败结果独有的标记，成功输出绝不会以其开头，否则会把成功
        结果误判为失败。匹配大小写不敏感。
        """
        marker = prefix.strip().upper()
        if marker:
            cls._extra_plain_error_prefixes.add(marker)

    @classmethod
    def _plain_error_prefixes(cls) -> tuple[str, ...]:
        return cls._PLAIN_ERROR_PREFIXES + tuple(cls._extra_plain_error_prefixes)

    @staticmethod
    def has_error(value: Any) -> bool:
        """结构化字段明确指示错误时返回 True，否则返回 False。"""
        payload = ToolResultErrorDetector._normalize(value)
        if payload is None:
            return False
        return ToolResultErrorDetector._dict_has_error(payload)

    @staticmethod
    def has_explicit_success(value: Any) -> bool:
        """结构化字段明确指示成功时返回 True，否则返回 False。"""
        payload = ToolResultErrorDetector._normalize(value)
        if payload is None or "success" not in payload:
            return False
        if ToolResultErrorDetector._boolish_true(payload.get("success")):
            return True
        return False

    @staticmethod
    def ctx_has_error(ctx: AgentCallbackContext) -> bool:
        """从回调上下文推断工具调用是否发生错误。"""
        if ctx.exception is not None:
            return True
        tool_msg = getattr(ctx.inputs, "tool_msg", None)
        if tool_msg is not None:
            return ToolResultErrorDetector.has_error(getattr(tool_msg, "content", None))
        return False

    @staticmethod
    def infer_record_has_error(
        tool_result: Any,
        ctx: AgentCallbackContext,
    ) -> bool:
        """推断单次工具调用是否计入 unknown_tool 连续错误 streak。

        tool_result 能明确判定成功/失败时以其为准；仅在结果不可解析时
        才回退到 ctx.exception / tool_msg，避免成功结果被 ctx 误判为错误。
        """
        if ToolResultErrorDetector.has_error(tool_result):
            return True
        if ToolResultErrorDetector.has_explicit_success(tool_result):
            return False
        return ToolResultErrorDetector.ctx_has_error(ctx)

    @staticmethod
    def _normalize(value: Any) -> dict | None:
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            dumped = model_dump()
            if isinstance(dumped, dict):
                return dumped
        if hasattr(value, "success"):
            return {
                "success": getattr(value, "success", None),
                "data": getattr(value, "data", None),
                "error": getattr(value, "error", None),
            }
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            if text.startswith("{"):
                try:
                    parsed = json.loads(text)
                except (TypeError, ValueError):
                    parsed = None
                if isinstance(parsed, dict):
                    return parsed
            if ToolResultErrorDetector._REPR_SUCCESS_FALSE.match(text):
                return {"success": False}
            if ToolResultErrorDetector._REPR_SUCCESS_TRUE.match(text):
                return {"success": True}
            upper = text.upper()
            for prefix in ToolResultErrorDetector._plain_error_prefixes():
                if upper.startswith(prefix):
                    return {"success": False, "error": text}
        return None

    @staticmethod
    def _dict_has_error(payload: dict, *, check_data: bool = True) -> bool:
        if "success" in payload:
            if ToolResultErrorDetector._boolish_false(payload.get("success")):
                return True
            if ToolResultErrorDetector._boolish_true(payload.get("success")):
                return False
        if (
            ToolResultErrorDetector._boolish_true(payload.get("is_error"))
            or ToolResultErrorDetector._boolish_true(payload.get("isError"))
        ):
            return True
        status = payload.get("status")
        if isinstance(status, str) and status.strip().lower() in ToolResultErrorDetector._ERROR_STATUSES:
            return True
        result_type = payload.get("result_type")
        if isinstance(result_type, str) and result_type.strip().lower() == "error":
            return True
        err = payload.get("error")
        if err is not None and str(err).strip() and str(err).strip().lower() != "none":
            return True
        for key in ToolResultErrorDetector._EXIT_KEYS:
            code = payload.get(key)
            if isinstance(code, int) and code != 0:
                return True
        if check_data:
            data = payload.get("data")
            if isinstance(data, dict) and ToolResultErrorDetector._dict_has_error(data, check_data=False):
                return True
        return False

    @staticmethod
    def _boolish_false(value: Any) -> bool:
        if value is False:
            return True
        return isinstance(value, str) and value.strip().lower() in {"false", "0", "no"}

    @staticmethod
    def _boolish_true(value: Any) -> bool:
        if value is True:
            return True
        return isinstance(value, str) and value.strip().lower() in {"true", "1", "yes"}
