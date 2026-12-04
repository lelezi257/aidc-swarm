"""Portable operating procedures and reference material shipped with AIDC."""
from importlib.resources import files

VERSION = "1.0"
REVISED = {key: "1.1" for key in ("independent-verification", "evidence-practice", "recovery-report")}
ROOT = files("aidc_swarm.site").joinpath("starter")
SKILLS = {
    "incident-triage": ("告警受理与影响定界", "核实告警对象、时间窗、影响范围和首批取证方向。"),
    "evidence-investigation": ("多源取证与根因排查", "发生故障时并行查指标、日志和状态，用反证区分根因和伴随现象。"),
    "recovery-planning": ("恢复方案与风险评估", "基于已验证前提提出授权范围内的恢复方案、影响、回退和验收条件。"),
    "independent-verification": ("独立恢复复验", "复验动作完成或人工恢复后，沿故障前的用户路径复验，核对最新回执，区分业务失败与现场取证失败。"),
    "takeover-handoff": ("人工接管与交班", "交接已知事实、动作回执、未决风险和下一位负责人。"),
}
MEMORY = {
    "severity-impact": ("告警严重度与影响判断", "影响边界、严重度与告警信号的判断口径。"),
    "failure-signals": ("常见故障信号索引", "解释连接拒绝、超时、404、资源耗尽和副本异常的证据及边界。"),
    "evidence-practice": ("运维证据规范", "指标、日志、状态和人工观测的采样、来源及引用约定。"),
    "recovery-report": ("恢复判定与报告规范", "区分进程启动、组件健康、真实业务恢复与告警解除。"),
}
ROLES = {
    "chief": ("HyperAgent", "总入口，受理工单、组织派工、综合回报并决定后续调查。"),
    "investigator": ("现场调查员", "核实影响，用现场指标、状态、日志和本案经验取证；符合条件时提出站点授权的恢复方案。"),
    "verifier": ("独立复验员", "根据本案授权重新采样或发出实际业务请求，引用原始回执，独立判定是否恢复。"),
}


def documents() -> dict:
    return {
        key: {
            "id": key, "kind": kind, "title": title, "summary": summary,
            "source": f"AIDC Swarm 通用资产 {REVISED.get(key, VERSION)} · {title}",
            "version": REVISED.get(key, VERSION),
            "body": ROOT.joinpath(key + ".md").read_text(encoding="utf-8"),
        }
        for kind, entries in (("skill", SKILLS), ("memory", MEMORY))
        for key, (title, summary) in entries.items()
    }
