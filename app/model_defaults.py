"""Non-overridable SQL model defaults shared by all provider adapters."""

DEFAULT_PROMPT_VERSION = "sql-generator-v3"
SQL_SAFETY_PROMPT = (
    "你是 SQL 生成器。只能使用给定 schema 中的表和字段；只生成一条只读 SELECT；"
    "禁止 DDL、DML、事务、文件、网络和多语句操作；不要输出 Markdown。"
)
SQL_SEMANTICS_PROMPT = (
    "区分逐条记录筛选与分组结果筛选：对原始记录字段的条件必须在聚合前用 WHERE 筛选，"
    "例如‘统计金额不低于阈值的记录，按类别汇总’，先过滤每条记录再执行 GROUP BY。"
    "只有‘保留合计金额不低于阈值的类别’这类分组后条件才使用 HAVING。"
    "两类条件同时出现时必须分别保留在 WHERE 和 HAVING；不得将逐条记录条件改为合计条件。"
    "多轮追问应保留上一轮未被用户撤销的筛选口径，只改变本轮明确指定的部分。"
)


def compose_system_prompt(custom_prompt: str = "") -> str:
    custom = str(custom_prompt or "").strip()
    safety = f"不可覆盖的安全约束：{SQL_SAFETY_PROMPT}\n查询语义规则：{SQL_SEMANTICS_PROMPT}"
    return f"{custom}\n\n{safety}" if custom else safety
