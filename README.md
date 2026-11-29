# LocalTrip AI 本地 MVP

> 最新普通产品功能：[product_iteration/README.md](product_iteration/README.md)。快速/深度模式、调用失败规则降级、收藏、单候选追问已实现；98项测试通过，无新付费调用。评分不是继续开发的前提。

> 最新逐条评分页面见[item_review/README.md](item_review/README.md)：不再手填数量，逐条选支持／不支持／无法判断，系统汇总；旧评分保留，自评与独立复核分列。

> 最新F06/F09分阶段链路、独立评分和“自己先试用”步骤见[semantic_work/README.md](semantic_work/README.md)。API模式最多4次请求；80项离线测试通过，独立人工评分和真实用户实验尚待操作。

> 最新建议优先版：[ux/README.md](ux/README.md)。咨询页先给结论，再展开依据与完整记录；补齐证据约束下的时段、口味、预算等建议。本轮无新付费调用，旧评估和数据保留。

> 最新2026-11-26标准核对与修复入口：[repairs/README.md](repairs/README.md)。原始真实评估和标准保留；修复以离线回放验证，没有新付费调用。

> **Phase 2 已增量更新：请优先阅读 [README_PHASE2.md](README_PHASE2.md)。** 现已完整读取四份交接资料并迁移10实体。下文是Phase1运行说明和当时的数据边界；其中“未附资料”的描述只属于历史阶段。本轮结果与真实API配置见phase2/目录，Phase1测试报告和原30条合成结果保持不变。

Python + Streamlit + SQLite，可配置兼容 Chat Completions 的 LLM API。开发前已检查数据，见 [DATA_AUDIT.md](DATA_AUDIT.md)：本轮有14项明确要求，但没有附PRD v1.2全文、广州/喀什原始旅行资料及原15条验收逐条文本。正式库初始为空，未提供的事实保持null；不再读取旧截图。

## 本地运行（Windows PowerShell）

在项目目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

若已安装uv，可用 `uv venv .venv` 和 `uv pip install --python .venv/Scripts/python.exe -r requirements.txt`。已有项目环境直接运行第三行。打开终端显示的本机地址，通常为 http://127.0.0.1:8501 。实际测试为Python 3.14.5 / Streamlit 1.67.0；requirements-lock.txt保存本次全部依赖版本，可替代requirements.txt用于复现，其他Python版本未测试。

## 无API演示与真实API配置

默认**规则驱动演示，不调用LLM**：规则识别城市、数字时间，词项检索，展示人工审核Evidence；空库时返回证据不足。不冒充模型推理。

API配置通过环境变量，`.env.example`仅为参考，应用不会自动加载.env：

```powershell
$env:LOCALTRIP_MODE='api'
$env:LLM_BASE_URL='https://api.openai.com/v1'
$env:LLM_MODEL='你的兼容模型名称'
$env:LLM_API_KEY='你的密钥'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

密钥不写代码、日志或数据集。模型接收问题和本次召回的正式原文，不接收隔离内容、标准答案或环境变量。要求返回纯JSON，网络/格式/校验失败时不生成建议，不静默切换成假AI。真实服务兼容性尚未联调。

## Sources / Evidence / POI

|对象|内容|
|---|---|
|Sources|程序生成ID、接收时间和状态；人工输入城市、地点、原文、可选观察日期及素材类别|
|Evidence|程序生成ID，关联source_id、poi_id；人工审核field/value/quote，保留原文及创建时间|
|POI|程序生成ID、城市、地点名；未提供地址/价格/营业时间/日期为null，通过Evidence展示多值字段|

多值Evidence为已知字段视图，不把单条评论自动覆盖到POI字段，以免覆盖冲突。观察时间为人工提供，不代表已独立核验；程序接收时间不能替代旅行日期。

页面“隔离区”导入原文后默认quarantine。模拟评论、冲突和攻击需勾选模拟，禁止审核成正式来源。本地维护者核对出处后执行：

```powershell
.\.venv\Scripts\python.exe review.py 来源UUID --confirm-original-checked
# 建立字段证据；值和quote必须替换成真实原文的连续子串
.\.venv\Scripts\python.exe review.py 来源UUID --confirm-original-checked --field experience --value '原文值' --quote '包含该值的原文片段'
```

支持opening_hours、localness、experience、address、price、other。模型只产生当次建议，不能写入正式Evidence、POI或修改源ID/时间/权限。维护者可以核对后用上述命令保存。人工接受不等于实时核验。当前是本地单人文件权限边界，无登录系统，请勿作为公开生产服务。

## 检索与输出

自然语言 → 城市过滤及中文重叠二元词项Top8 → LLM意图/提取/跨内容关联 → 程序校验 → 结构化结果。没有向量召回或模型重排，召回不足可能漏答。字段必须引用本次正式来源，quote必须在原文中，value必须在quote中；文本一致不能证明语义真实，否定、条件、上下文理解仍需人工复核。

状态区分：有观察日期标历史，无日期标时间未知；所有片段都标未实时核验；跨片段推断单独展示并关联已通过引用的来源，不当作事实。当前通过字段中同城同地点同字段不同值标潜在冲突，未穷尽库内全部冲突，也不判定真假或时间变化。空证据不能凭产品期望回答部分店家营业。

传统基线按城市和地点精确筛选同一正式库，展示原文及结构化Evidence，不调用模型。

## 用户任务、消费决策与匿名记录

选择T01（是否前往）、T02（local证据）、T03（冲突判断），声明使用demo/api/baseline，点击开始，查询阅读后提交“去/不去/需要更多信息”和1–5信心值。计时覆盖任务开始到决策提交，不等于API延迟。模式由参与者声明，未验证实际操作，不构成随机实验。

自愿勾选后才写task_records：随机任务ID、任务编号、模式、起止时间、耗时、决策、信心；无姓名、设备ID、问题或自由文本。主键拒绝重复记录。不勾选仅在会话展示，可下载。查询计时记录另行勾选，仅存随机ID、时间、模式、耗时和计数。素材可能含个人信息，导入前请去除无关敏感内容。runtime/保存本机SQLite，停止服务后可备份或删除以清空。

## 测试和独立30条评估

```powershell
.\.venv\Scripts\python.exe -m unittest test_core test_ui test_acceptance -v
.\.venv\Scripts\python.exe evaluate.py --mode demo --output evaluation/demo-results.json
# 已配置API才运行：会发送30次请求，可能产生费用
.\.venv\Scripts\python.exe evaluate.py --mode api --output runtime/api-evaluation.json
```

ACCEPTANCE.md是根据本轮需求拟定的F01–F15，不冒称已取得原用例。evaluation/model_cases.jsonl独立保存30条题目及标准，fixtures.json是明确标注的合成素材。评估每题临时独立数据库，不写正式库；模型不接收标准答案，应用不加载评估数据。data/evaluation.json保留此前4条原则标准。

评估器只检查必要引文命中、禁止字段和部分弃答条件，不能自动评价语义完整性、推断合理性或真实用户效果。所有结果保留人工复核pending。规则演示30/30不等于LLM准确率100%。实测见TEST_RESULTS.md。

## 目录说明

|文件|用途|
|---|---|
|app.py|咨询、基线、隔离知识库、用户任务四个页面|
|core.py|数据库、检索、API、校验、计时和匿名记录|
|review.py|本地人工审核与Evidence写入|
|evaluate.py|独立离线评估入口|
|data/|可见产品片段和原有4条原则标准，非旅行事实|
|evaluation/fixtures.json|合成评估素材，不进入正式库|
|evaluation/model_cases.jsonl|30条独立评估题及标准答案|
|evaluation/demo-results.json|本轮规则演示逐题实测输出|
|test_core.py、test_ui.py、test_acceptance.py|回归及15条验收|
|DATA_AUDIT.md、ACCEPTANCE.md、PRD.md、TEST_RESULTS.md|数据审计、验收、实现范围、实测结果|
|requirements.txt、requirements-lock.txt、.env.example|依赖和环境变量示例|
|runtime/|本机数据库，Git和交付包排除|

## 完成状态与限制

已实现：三类知识库、原文保存/检索、API提取及关联接口、字段追溯、状态区分、外部隔离与人工审核、传统基线、任务计时与消费决策、自愿匿名记录、测试和评估工具。

演示：无密钥规则解析、人工Evidence读取、合成评估；注入模拟模型仅测试数据契约，不代表真实API。

尚未实现：自动外部交叉验证、实时全网检索、完整规划Agent、地图API、自动视频解析、向量检索、多用户认证、完整语义真实性校验。

尚未验证：真实API兼容性和模型效果、广州/喀什真实案例、PRD v1.2及原15条逐项一致性、人工视觉验收、真实参与者决策效果和AI对基线提升。没有上线或上传GitHub。
