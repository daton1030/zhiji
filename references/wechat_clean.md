# 微信导出文件的离线清洗

只读用户主动提供的本地文件。脚本不连接微信，不解密数据库，不查找目录，不加载媒体，不执行消息内容，不创建联系人、待办或提醒。用 Python 3.9 以上版本和标准库，按文件读入内存。请在私人目录操作，报告含原话和标识，**没有加密**。用新文件名保存每次输出。

## 先核对格式

只接受下述 UTF-8 模板，可带 BOM。先核几条原文、编号体系、时区和接收账号。任意聊天截图、自由排版的文字或其他工具的专有导出请另作识别。需映射字段时保留原文件和对应行号，不用昵称补编号。输入副本的位置须能追溯到原文件。

| 字段 | 填法 |
|---|---|
| time | ISO 时间，例如 `2025-01-01T00:00:00Z` 或 `2025-01-01 08:00:00`，无时区须给固定偏移。也支持十位秒或十三位毫秒时间戳 |
| account | 导出所属账号的稳定代号 |
| chat_type / chat_id | 两列。私聊填 `private`，群聊填 `group`。另填稳定会话号或群号 |
| sender_id / msg_id | 两列。原发送者稳定代号和消息号。未知留空，勿填昵称或默认 0。编号建议用字符串，保留前导零 |
| type | `text system recall quote image voice video file sticker link call` 中的一种 |
| text | 原始正文，允许空。不要把语音或图片的占位符当作原话 |

上表八列必需。可选字符串字段有显示名 `sender_name`、引用原文 `quote`、提及对象 `mentions`、指向的消息号 `target_id` 和状态 `status`（空、ok、failed、pending、recalled）。引用与正文分开填。系统消息明确标 `system`，普通正文出现“系统消息”仍按正文处理。无编号的常见占位如 `0`、`-`、`unknown`、`self`、`我` 视为未确认。姓名仅留作来源注记。

- CSV 第一行为字段名，正文含逗号、换行或双引号时遵守 CSV 引号规则。
- TXT、MD 或 Markdown 使用相同表头与引号规则，分隔符改为一个实际制表符。文件只放制表文本，不放代码围栏或 Markdown 管道表格。
- JSON 为对象数组或单对象。JSONL 每个非空行一个对象。额外字段、重复键、非法日期、坏行或未知类型列入错误。无法解析的整体 JSON、表头或编码按文件记一项，破损引号可能导致剩余行合记为一段。

## 虚构示例

把以下两行存成 `first.csv`。

```csv
time,account,chat_type,chat_id,sender_id,msg_id,type,text
2025-01-01 08:00:00,A,group,G,U1,001,text,到北门
```

把以下两行存成 `later.jsonl`。

```json
{"time":"2025-01-01T00:00:00Z","account":"B","chat_type":"group","chat_id":"G","sender_id":"U1","msg_id":"001","type":"text","text":"到北门"}
{"time":"2025-01-01T00:01:00Z","account":"B","chat_type":"group","chat_id":"G","sender_id":"U1","msg_id":"002","type":"recall","text":"","target_id":"001"}
```

从技能根目录运行。命令最后可并列多个导出文件。将 `demo` 换成已确认互通的编号体系代号，不同体系分开跑。夏令时等跨偏移场景应逐条提供带时区的时间。

```sh
python3 -B scripts/clean_wechat.py --scope demo --offset +08:00 -o first-report.json first.csv
python3 -B scripts/clean_wechat.py --scope demo --offset +08:00 --previous first-report.json -o next-report.json later.jsonl
python3 -B scripts/test_clean_wechat.py -v
```

第二次预期返回 2，表示有待核内容。此时终端汇总如下。

```json
{"scanned":2,"added":2,"replayed":0,"observations":3,"errors":0,"messages":2,"duplicates":1,"text":0,"system":0,"review":2}
```

消息 001 保留两个接收位置，标 `recall_target`。002 标 `recall` 和 `empty`。两条都转入待核。使用 next-report.json 作为上次报告并换新输出，再读同一 later.jsonl，新增 0，重读 2。

## 怎么回查

- 本次 `scanned = added + replayed`。累计 `observations = errors + messages + duplicates`，其中 `messages = text + system + review`。这些是输入条目、错误单元和合并结果的数量，不能当作独立证据数。空白行及表头不计。返回 0 表示报告无待核和错误，2 表示报告有待核或解析错误，1 表示运行失败，不能采用输出。
- `coverage_utc` 是可解析消息最早至最晚的 UTC 时间，不证明中间无缺口。`messages` 按时间排列，`text` 保留原文，`clean` 只整理首尾空白和换行。`sources` 记首次看见的文件名、文件摘要、位置、原时间、接收账号和显示名。行号与 JSON 数组位置从 1 开始。错误见 `errors` 的文件与位置，回查原件修正映射。汇总不在终端打印原话。
- 私聊按账号、会话号、消息号，群聊按同一编号体系下的微信平台、群号和消息号匹配。原发送者、时间、原话及类型等一致才折叠。冲突项各自保留，标 `id_conflict`，`author` 置空。缺号、身份不明分开待核。仅在同一体系中按稳定发送者代号对照，不凭同名合并，不把缺号的多份副本算成多次证实。
- `route` 区分正文、系统提示和待核。检查 `flags` 中的撤回、引用、提及、媒体、空正文、发送失败及待发送。独立撤回通知有明确目标号才回查相同会话。目标缺失或无法对应时复核附近记录。通知冲突时，涉及的目标各自标记 `recall_disputed` 待核，不推断撤回已生效。消息自身状态为 `recalled` 时仅标 `self_recalled`，不影响被引用原话。系统提示只有在编号、身份、正文完整且无其他待核标记时才单独分流。引用、提及和转发均不能直接作为本人承诺。媒体内容仍须另核。
- `--previous` 仅用同一体系、偏移和格式的完整上次报告。校验摘要只查意外损坏。按原路径、位置及条目内容识别重读。移动文件、重新排序或改写内容可能增加来源，缺号时仍分开待核。增量保留历史错误和冲突，修正后如需替换历史，另用完整已核输入新建报告。保留来源版本和旧报告，不自动覆盖、删除或核销。
