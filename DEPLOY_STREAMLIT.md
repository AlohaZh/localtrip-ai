# LocalTrip AI 免费上线指南（Streamlit Community Cloud）+ 小规模用户实验包

## 一、Streamlit Community Cloud 是什么？要花钱或新注册吗？
- **是什么**：Streamlit 官方提供的免费托管平台，可以直接把你 GitHub 仓库里的 `app.py` 变成一个所有人点开就能用的公网网页（形如 `https://localtrip-ai.streamlit.app`）。
- **需要新注册吗**：**不需要**，直接用你现有的 **GitHub 账号一键授权登录**即可，完全免费、无需绑卡。
- **数据安全**：本仓库已通过 `.gitignore` 屏蔽 `.env`、`.venv/` 和 `runtime/`；并在代码中加入了 `LOCALTRIP_PUBLIC_DEMO=1` 公开安全模式（自动隐藏本地评分与导出入口、关闭共享库写入、给每个访客设置单会话 AI 调用限额、首次启动自动从 `02_Travel_Source_Data.md` 初始化数据）。

---

## 二、5 步上线操作清单（约 5 分钟）

### 第 1 步：把代码推到你的 GitHub 仓库
在 GitHub 网页右上角点击 **New repository**，新建一个仓库（例如 `localtrip-ai`，选 **Public** 即可免费部署）。

在本地 PowerShell 中执行（把 `<你的用户名>` 换成你的 GitHub 用户名）：
```powershell
cd D:\su化中\localtrip-ai
git status
# 确认输出中绝对没有 .env、runtime/ 或 API Key
git add app.py core.py note_analyzer.py public_config.py study_ui.py ui_components.py decision_support.py evidence_comparison.py evidence_processing.py phase2_logic.py product_features.py migrate_travel.py research.py semantic_pipeline.py requirements.txt 02_Travel_Source_Data.md .gitignore README.md DEPLOY_STREAMLIT.md
git commit -m "Add pasted travel note analyzer and public demo safety mode"
git remote add origin https://github.com/<你的用户名>/localtrip-ai.git
git branch -M main
git push -u origin main
```
*(如果之前已经绑定过 `origin`，跳过 `git remote add` 直接 `git push` 即可。)*

### 第 2 步：用 GitHub 登录 Streamlit Community Cloud
1. 打开 [https://share.streamlit.io](https://share.streamlit.io)
2. 点击 **Continue with GitHub** 登录并授权。

### 第 3 步：选择仓库并配置公开安全模式
1. 点击右上角 **Create app** → **Deploy a public app from GitHub**。
2. 填写：
   - **Repository**：`<你的用户名>/localtrip-ai`
   - **Branch**：`main`
   - **Main file path**：`app.py`
3. 点击下方 **Advanced settings…**，在 **Secrets** 框中粘贴以下内容（把密钥换成你的真实 DeepSeek Key；如果只想先开 0 成本纯规则演示版，可以不填 `LLM_*` 三行）：
```toml
LOCALTRIP_PUBLIC_DEMO = "1"
LOCALTRIP_PUBLIC_API_LIMIT = "8"
LOCALTRIP_MODE = "demo"
LLM_API_KEY = "你的真实API密钥"
LLM_MODEL = "deepseek-flash"
LLM_BASE_URL = "https://api.deepseek.com/v1"
# 可选：若想对花体字/复杂小红书截图启用更高精度的多模态视觉识图（如智谱 glm-4v-flash / 通义 qwen-vl-plus / Gemini），可额外配置以下三行；不配也会自动通过 packages.txt 启用免费中文 Tesseract OCR
# VISION_API_KEY = "你的视觉模型密钥"
# VISION_MODEL = "glm-4v-flash"
# VISION_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
```
4. 点击 **Deploy!**，等待约 1–2 分钟即可获得公开访问链接。

### 第 4 步：上线后 30 秒冒烟自检
打开生成的链接，确认 4 件事：
1. 左侧边栏显示「🌐 公开体验模式」与剩余 AI 调用次数，**没有**「进入独立评分工作台」；
2. 顶部「自然语言咨询」输入问题点击「分析与检索」能正常出建议；
3. 顶部「粘贴笔记解析」选一个内置示例，点「开始防白跑解析」能立刻吐出时段、避坑和核实清单；
4. 「隔离区与知识库」显示已关闭共享写入保护提示。

---

## 三、小规模外部用户对照实验（6–8 人 · 每人 10 分钟）操作包

上线后，你可以直接把链接发给 **6–8 位不熟悉广州/喀什资料的同学或朋友**，让他们远程完成对照体验并把结果发回给你汇总：

### 邀请话术（可直接复制发微信）
> 哈喽！我在做一个面向自由行“种草后防白跑”的 AI 小工具，想请你帮我做个 10 分钟的体验测试，帮我挑挑毛病～
>
> 1. 电脑打开链接：`（粘贴你的 Streamlit 链接）`
> 2. 勾选左侧边栏 **「进入隔离的对照实验工作台」**
> 3. 测试阶段选 **「其他用户可用性试用」**，顺序组选 **`A→C`（单号同学）或 `C→A`（双号同学）**，C 方案模式选 **「真实 LLM API」**
> 4. 依次完成 **第 1 轮** 和 **第 2 轮**，每轮提交后点 **「下载本轮任务记录」**，把两个 `.json` 文件发给我，顺便告诉我哪里最不好用/最卡顿就行，非常感谢！

### 实验数据收集后怎么写进简历？
把收到的 `self-pilot-task.json` 发给我，我可以帮你跑脚本自动统计：
- 有效参与人数、任务完成率（包含超时/退出样本，绝不删差样本）；
- 方案 A（人工阅读）vs 方案 C（LocalTrip AI）的**平均决策耗时对比**与**信心评分变化**；
- 真实用户提出的 **2–3 条体验问题**以及你据此完成的**上线后二次迭代**。
