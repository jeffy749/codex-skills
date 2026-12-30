# Codex 实用技能集

七个中文 Codex Skill，可以单独安装，也可以作为一个插件安装。适配 GPT‑6.3 Astra 的工作流，但不固定模型、不改 Codex 配置。技能按当前会话实际可用的文件、音视频和协作工具工作。五个辅助脚本只用 Python 3.9+ 标准库；目录盘点脚本面向 macOS / Linux。

## 安装：二选一

先下载或克隆仓库。保留 `skills/` 下的完整目录。已有旧版时，检查项目的 `.agents/skills/`、用户的 `~/.agents/skills/` 和旧版 `${CODEX_HOME:-$HOME/.codex}/skills/`。先备份自定义改动，避免同时启用两份；审美账本在安装目录之外，不要搬动。

### 方式一：装一个独立技能

只在当前项目使用，复制到目标项目的 `.agents/skills/`。在所有项目使用，复制到 `~/.agents/skills/`。例如，在仓库根目录为当前用户安装「编剧之眼」（macOS / Linux）：

```bash
mkdir -p "$HOME/.agents/skills"
if [ ! -e "$HOME/.agents/skills/writer-eye" ] && [ ! -L "$HOME/.agents/skills/writer-eye" ] &&
   [ ! -e "${CODEX_HOME:-$HOME/.codex}/skills/writer-eye" ] && [ ! -L "${CODEX_HOME:-$HOME/.codex}/skills/writer-eye" ]; then
  cp -R "skills/writer-eye" "$HOME/.agents/skills/"
else
  printf '%s\n' '已有 writer-eye，未覆盖。'
fi
```

新会话中试一句：`$writer-eye 把“错过末班车的人捡到一盒未寄出的信”写成一分钟短片提纲，给两个结尾。`

### 方式二：整包安装

使用支持插件的 Codex CLI，在仓库根目录执行。市场入口是 `.agents/plugins/marketplace.json`，插件清单是 `plugin.json`。这会注册本地来源，请保留源目录。无需 MCP 连接、后台服务或额外账号。

```bash
codex plugin marketplace add "$PWD"
codex plugin add codex-skills@jeffy749-local
codex plugin list --marketplace jeffy749-local
```

开启新会话，输入 `$` 选择技能，或用 `/skills` 查找。独立安装用 `$writer-eye`；插件安装用 `$codex-skills:writer-eye`，以当前技能列表为准。若 CLI 不支持插件，用方式一即可。要卸载整包，执行 `codex plugin remove codex-skills@jeffy749-local`。不再使用此来源时，执行 `codex plugin marketplace remove jeffy749-local`。

## 选哪个？怎么用？

下表使用独立技能名。整包安装时，在技能名前加 `codex-skills:`。

| 技能 | 给 Codex 的示例指令 |
| --- | --- |
| [编剧之眼](skills/writer-eye/SKILL.md) | `$writer-eye` 把这个点子写成一分钟短片，先给人物动机和三段情节。 |
| [议会系统](skills/council/SKILL.md) | `$council` 请独立比较本地部署和托管服务，互相质疑后给结论和分歧。 |
| [项目接管者](skills/project-takeover/SKILL.md) | `$project-takeover` 只读梳理这个仓库：入口、依赖、启动方式，先不改代码。 |
| [Mac 管家](skills/mac-butler/SKILL.md) | `$mac-butler` 只读盘点我指定的目录，找出最占空间的文件，不删除。 |
| [软件鉴赏家](skills/app-anatomy/SKILL.md) | `$app-anatomy` 看这三张我提供的界面截图，说明用户完成任务的路径和容易卡住的地方。 |
| [自动化猎人](skills/automation-hunter/SKILL.md) | `$automation-hunter` 看这份每周操作清单，按省时和维护成本排出最值得自动化的三项。 |
| [审美之眼](skills/taste-eye/SKILL.md) | `$taste-eye` 用这两张海报做盲选，只比较留白，不把选择当成我的长期偏好。 |

只分析时不创建任务、不改项目、不写偏好。软件鉴赏家只分析可见交互；Mac 管家只做读操作。独立评审需要实际可用的子代理；单人推演不计票。示例使用公开或虚构数据，不要提交密码、密钥、真实课堂记录和邮件。

## 验证

在仓库根目录运行以下检查。第一条在临时目录测试脚本和样例；第二条用临时用户目录测试两种安装路径，调用本地 Codex 的 `skills/list`，核对七个技能的启用状态、元数据和资源。两条都不调用模型，也不改你的安装或审美账本。

```bash
python3 -I -B -X utf8 tests/test_skills.py -v
python3 -I -B -X utf8 tests/smoke_codex.py
```

模型实测要另开会话，选择 GPT‑6.3 Astra，使用上表的示例。一个可复算的检查：请自动化猎人用自带的 `assets/tasks.csv` 按 7 天观察、4 周预测计算。「整理课程讲义」应为每周净省 23 分钟、4 周净省 47 分钟。仅有加载结果时不等于已验证模型执行。

[Skills 使用说明](https://learn.chatgpt.com/docs/build-skills) · [插件打包规范](https://developers.openai.com/plugins/build/plugins) · [GPT‑6.3 Astra 指南](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-6.3-astra)

## 许可

本仓库内的原创 Skills、使用说明和示例，按 MIT 许可证发布，详见 [LICENSE](LICENSE)。本许可不适用于聆刻（LectoLive）或本仓库以外的项目和材料。
