# 主页美化维护说明（此文件不会显示在个人主页上）

## 文件结构
- `README.md`：个人主页展示内容（GitHub 只渲染根目录的 `README.md`）
- `assets/`：深色火焰橙波浪 Banner、打字动画 SVG、技能图标墙（已下载到本仓库，不依赖第三方在线渲染服务）
- `profile/`：GitHub Actions 自动维护的统计卡、语言占比卡、贪吃蛇 SVG（深浅两套配色）
- `scripts/generate_profile.py`：纯 Python 标准库统计脚本，从 GitHub GraphQL + Search API 汇总数据（**不输出任何私有仓库名、描述或链接**）
- `scripts/verify_and_promote.py`：校验与保护脚本，新图不合格或数据异常骤降时**拒绝覆盖旧图**
- `.github/workflows/update-profile.yml`：每天北京时间 03:23 自动刷新卡片
- `.github/workflows/keep-alive.yml`：每月自动一次轻量提交，防止 GitHub 因 60 天无活动暂停定时任务

## 自动刷新与 Token 保护逻辑
1. **当前状态**：仓库 Secrets 中已配置 `PROFILE_TOKEN`（含 `repo` 权限），统计卡与贪吃蛇都能统计到私有仓库的贡献。
2. **未配置 `PROFILE_TOKEN` 时的保护逻辑**：
   - `PROFILE_TOKEN` 一旦不存在（例如被删除或过期后失效导致数据骤降），工作流**绝不会用仅有公开数据的卡片覆盖你现有的全量卡片**，而是保留原卡片不变。
   - 额外兜底：即使 Token 存在但返回的累计提交数、仓库数、年度贡献、活跃天数相比上次正常值骤降（低于设定阈值），或生成的 SVG 含报错信息/结构不完整，脚本同样会拒绝覆盖。
3. **关于 `PROFILE_TOKEN` 的安全性**：
   - 它只被传递给我们自己编写的纯 Python 标准库脚本（仅向官方 `api.github.com` 发送只读 GET/POST 请求）和贪吃蛇读取接口，**不执行任何第三方 Action 代码**。
   - 注意：当前使用的是 classic `gh` 授权 Token（默认长期有效或遵循账户设定）。以后更换 Token 时，只需在本仓库 `Settings → Secrets and variables → Actions` 更新 `PROFILE_TOKEN` 的值即可。

## 想改文案 / 配色
- 自我介绍、代表项目简介：直接编辑根目录 `README.md`（已用 `<picture>` 的 `prefers-color-scheme` 适配深色与浅色模式）。
- 卡片配色：编辑 `scripts/generate_profile.py` 顶部的 `DARK` / `LIGHT` 字典后手动运行一次 `python3 scripts/generate_profile.py`。
