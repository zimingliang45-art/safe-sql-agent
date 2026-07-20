"""Streamlit UI for the safety-first SQL Agent demo."""

from pathlib import Path
import re
import sqlite3

import streamlit as st

from safe_sql_agent.llm import generate_sql
from safe_sql_agent.security import SQLSafetyError, execute_read_only, validate_read_only_sql


DB_PATH = Path(__file__).parent / "student.db"


def open_local_database() -> sqlite3.Connection:
    uri = f"file:{DB_PATH.resolve()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def extract_select(text: str) -> str:
    """Extract a model-proposed SELECT while keeping validation separate."""
    fenced = re.search(r"```(?:sql)?\s*(SELECT[\s\S]*?)```", text, re.IGNORECASE)
    candidate = fenced.group(1) if fenced else text.strip()
    select_start = re.search(r"\bSELECT\b", candidate, re.IGNORECASE)
    if not select_start:
        raise SQLSafetyError("模型没有返回 SELECT 查询")
    return validate_read_only_sql(candidate[select_start.start() :])


def build_schema(conn: sqlite3.Connection) -> str:
    rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
    return "\n".join(f"{name}: {definition}" for name, definition in rows)


st.set_page_config(page_title="Safe SQL Agent", page_icon="🔒")
st.title("🔒 Safe SQL Agent")
st.caption("自然语言查询本地 SQLite 数据；所有 SQL 必须通过只读安全校验。")

if not DB_PATH.exists():
    st.error("示例数据库不存在，请先运行 sqlite.py 生成数据库。")
    st.stop()

conn = open_local_database()
st.sidebar.subheader("安全设置")
max_rows = st.sidebar.number_input("最多返回行数", min_value=1, max_value=500, value=100)
api_key = st.sidebar.text_input("Groq API Key（可选）", type="password")
model = st.sidebar.text_input("模型名称", value="llama-3.1-8b-instant")
st.sidebar.info("只允许 SELECT；模型只生成 SQL，系统校验后仍需人工确认执行。")

st.subheader("数据库结构")
st.code(build_schema(conn), language="sql")

question = st.chat_input("例如：哪个班级的平均分最高？")
if question:
    st.chat_message("user").write(question)
    if api_key:
        try:
            st.session_state["generated_sql"] = generate_sql(question, build_schema(conn), api_key, model)
        except Exception as exc:
            st.error(f"生成 SQL 失败：{exc}")
    else:
        st.info("未提供 API Key，请手动输入 SQL；也可以在左侧提供 Groq API Key 自动生成。")

sql_text = st.text_area("SQL 预览（只允许 SELECT）", value=st.session_state.get("generated_sql", ""), placeholder="SELECT ...")
if st.button("执行安全查询", type="primary"):
    try:
        safe_sql = validate_read_only_sql(sql_text)
        st.code(safe_sql, language="sql")
        result = execute_read_only(conn, safe_sql, max_rows=int(max_rows))
        st.dataframe([dict(zip(result.columns, row)) for row in result.rows], use_container_width=True)
    except (SQLSafetyError, ValueError) as exc:
        st.error(str(exc))
