# 中集 PDF 智能审图

单份 PDF 审查原型：说明书使用文字层提取，后续 7 类图纸各运行一个并行 VLM 事实提取任务，再由本地规则统一生成 40 项审查结果。

结果只有四种状态：`pass`、`finding`、`unreviewable`、`extraction_failed`。缺页、缺字段、低置信度或无对象级证据框时不会判定为通过。

## 启动

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
cp .env.example .env
# 先运行 codex login，确认本机 Codex CLI 已登录
.venv/bin/uvicorn backend.app:app --env-file .env --host 127.0.0.1 --port 8000
```

另开终端：

```bash
cd frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>。

## 输入边界

- 单个、未损坏的 PDF，不超过 5 MB、30 页。
- 说明书必须位于图纸之前，并包含可提取文字层。
- 图纸属于当前模板族：总图、门端图、侧板图、前端图、底架图、顶板图、商标图。
- 页面标题优先确定图纸角色；无文字标题的唯一页面按缺失角色确定。
- 图纸事实提取和最终汇总均通过本机 `codex exec` 运行；不需要单独配置模型 API Key。

## 验证

```bash
.venv/bin/python -m unittest discover -s tests/backend -v
cd frontend && npm run build && npm run e2e
```

40 项清单固定在 `backend/checks.py` 中。11 个需要客户要求、标准库或主数据的项目会显示“缺少判断依据”，不会伪造结论。
