# Codex 实用技能集

这是七个可以分别安装的自研 Codex Skill。

## 安装和调用

1. 用有权限的 GitHub 账号下载本仓库或克隆到本地。
2. 从 `skills/` 里选一个技能，**复制整个技能文件夹**。只在当前项目使用，放到项目的 `.agents/skills/`；想在同一用户的所有项目里用，放到 `~/.agents/skills/`。两处只选一处，已有同名技能时先核对，不要覆盖。
3. 在对应项目启动新的 Codex 会话。在输入框输入 `$` 选择技能，或在 CLI 中用 `/skills` 查看可用技能，再写清楚目标和材料。若没看到，先核对目录中是否有 `SKILL.md`、是否选对工作目录，然后新开会话再试。

例如，在仓库根目录为当前用户安装「编剧之眼」（macOS / Linux）：

```bash
mkdir -p "$HOME/.agents/skills"
if [ ! -e "$HOME/.agents/skills/writer-eye" ]; then
  cp -R "skills/writer-eye" "$HOME/.agents/skills/"
else
  printf '%s\n' '已有 writer-eye，未覆盖。'
fi
```

新会话中试一句：`$writer-eye 把“错过末班车的人捡到一盒未寄出的信”写成一分钟短片提纲，给两个结尾。`

## 选哪个？怎么用？

| 技能 | 给 Codex 的示例指令 |
| --- | --- |
| [编剧之眼](skills/writer-eye/SKILL.md) | `$writer-eye` 把这个点子写成一分钟短片，先给人物动机和三段情节。 |
| [议会系统](skills/council/SKILL.md) | `$council` 请独立比较本地部署和托管服务，互相质疑后给结论和分歧。 |
| [项目接管者](skills/project-takeover/SKILL.md) | `$project-takeover` 只读梳理这个仓库：入口、依赖、启动方式，先不改代码。 |
| [Mac 管家](skills/mac-butler/SKILL.md) | `$mac-butler` 只读盘点我指定的目录，找出最占空间的文件，不删除。 |
| [软件鉴赏家](skills/app-anatomy/SKILL.md) | `$app-anatomy` 看这三张我提供的界面截图，说明用户完成任务的路径和容易卡住的地方。 |
| [自动化猎人](skills/automation-hunter/SKILL.md) | `$automation-hunter` 看这份每周操作清单，按省时和维护成本排出最值得自动化的三项。 |
| [品味之眼](skills/taste-eye/SKILL.md) | `$taste-eye` 用这两张海报做盲选，只比较留白，不把选择当成我的长期偏好。 |

脚本和示例请以各目录的 `SKILL.md` 为准。运行脚本的技能可能需要 Python 3；依赖本机文件、界面或多个 Agent 的功能，要看当前 Codex 环境是否开放对应能力。示例用公开或虚构数据，不要提交密码、密钥、真实课堂记录和邮件。软件鉴赏家只分析可见交互；Mac 管家只做读操作。

[Codex 官方 Skills 使用说明](https://developers.openai.com/codex/skills)

## 许可

本仓库内的原创 Skills、使用说明和示例，按 MIT 许可证发布，详见 [LICENSE](LICENSE)。本许可不适用于聆刻（LectoLive）或本仓库以外的项目和材料。
