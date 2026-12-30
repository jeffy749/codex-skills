# 工作室操作

以下 S 是当前加载的 `SKILL.md` 所在绝对目录，脚本只用 Python 3.9+ 标准库。案例文字只是示例，别写进真实档案。读操作在空库返回空列表，不初始化数据。测试时把 `TASTE_EYE_HOME` 指向独立临时目录。正式使用时沿用用户已指定的账本；未指定时存放在 `$CODEX_HOME/taste-eye-data/taste.sqlite3`，未设置 CODEX_HOME 则用 `~/.codex`。账本与独立技能、插件安装目录分离，不随升级搬迁。

## 做一轮

```sh
python3 -I -B -X utf8 "$S/scripts/taste.py" pair \
  --scope "电影海报" --axis "标题字形" --case "校庆海报·第一稿" \
  --a "粗黑体" --b "宋体" --out "盲选.html" -- "图一.png" "图二.png"
```

图一对应 --a，图二对应 --b；网页每次打开会随机排位，导出的是实际处理而不是屏幕字母。文件名用中性名称，案例名不要泄题。重新载入后不可靠字母复原，请以导出结果为准。支持单张不超过 12 MiB 的 JPEG、PNG、WebP。脚本不裁图、不验证变量是否单一，须实际打开核对。页内包含原图字节及可能的元数据，盲选只是隐藏页面标签；仅交给原用户，不公开发布。

## 看记录、存结果

```sh
python3 -I -B -X utf8 "$S/scripts/taste.py" profile --scope "电影海报"
python3 -I -B -X utf8 "$S/scripts/taste.py" list --scope "电影海报"
python3 -I -B -X utf8 "$S/scripts/taste.py" import -- "taste-choices.json"
python3 -I -B -X utf8 "$S/scripts/taste.py" import --save -- "taste-choices.json"
```

profile 同时列出通用项；list 返回指定场景下的原始记录和 ID。两者不加 --scope 时查全库。导入默认只预览，用户明确要保存才加 --save。网页导出的空选项已排除。粘贴的同格式 JSON 可用 `import -` 走标准输入，不要把文本插入命令执行。每条须有 scope、axis、case、value、reason 五个字符串，reason 可空。

```sh
python3 -I -B -X utf8 "$S/scripts/taste.py" note --scope "电影海报" --axis "标题字形" --case "校园展映" --value "宋体" --reason "更像旧车票"
python3 -I -B -X utf8 "$S/scripts/taste.py" note --kind rule --scope "片尾字幕" --axis "排版" --case "本人明示" --value "固定左对齐"
python3 -I -B -X utf8 "$S/scripts/taste.py" forget 7
```

- 默认 choice 记录一次选择。用统一维度、选项名和稳定案例名；同一份材料重复试不换名字。两个不同案例在同一场景、同一维度都选相同处理才标「复现」，出现相反选择即标「有分歧」。脚本只计数，不能判断两例是否独立。
- rule 仅用于用户明说的长期规则，跨题材时才用「通用」。同一维度取最近一条明示，撤回后可能恢复旧规则，应重新查验。记录理由时只留必要短句，不保留原素材、私人信息或整份聊天。
- 同一场景、维度、案例相同内容重复写入不计两次。若与原记录冲突，整批不写。用户明确纠正时才对核过的同类条目使用 --replace，替换会得到新 ID。要删除先定位唯一 ID；按要求 forget 后再查 profile。选择与规则不得相互覆盖。
