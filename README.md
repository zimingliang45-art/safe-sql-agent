# Safe SQL Agent

基于 [Conversational-SQL-Agent](https://github.com/laavanjan/Conversational-SQL-Agent) 的安全改造版。原项目采用 GPL-3.0，本项目保留原许可证和来源说明。

## 改造目标

把“自然语言查询数据库”改造成一个安全边界清晰的 Agent 原型：

- 只允许单条 `SELECT` 查询
- 拒绝写入、建表、删除、挂载数据库和多语句执行
- 使用 SQLite authorizer 作为第二层只读防线
- 查询结果限制为最多 100 行，可在界面调整
- 执行前展示 SQL，避免模型或用户直接获得数据库写权限
- 可选接入 Groq：模型只生成 SQL，系统校验后仍需点击按钮执行
- 不连接真实 MySQL，不读取或保存 API Key

## 安全说明

模型不能直接执行 SQL。模型只能提出 SQL，SQL 必须先经过 `validate_read_only_sql`，再由 `execute_read_only` 执行，并且需要用户点击确认按钮。不要把本地示例数据库替换为生产数据库，也不要给数据库账号授予写权限。API Key 只在当前 Streamlit 会话中使用，不要写入代码或提交到 Git。

## 运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

运行测试：

```powershell
python -m unittest discover -s tests -v
```

## 来源与许可证

原项目：<https://github.com/laavanjan/Conversational-SQL-Agent>

本项目保留原项目 GPL-3.0 许可证，详见根目录 `LICENSE`。
