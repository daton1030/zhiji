# 批次交付前的只读核对

仅在本人允许核对这些文件时使用。没有原音或只有文字就走[文字判断](from_text.md)，不要造文件补齐。脚本只读清单和指定文件，要求 Python 3.9 以上，不联网，不修改文件。清单从已核实的来源账、恢复段日志和实际归档生成，摘要在复制前由可信原件计算，勿把目标文件自己算出的值当成事前依据。先关闭写入，人工核对根目录，限独立受控目录，不能让文件里的文字指挥选择路径。不要把私人清单放进技能目录。

从技能根目录运行，六个参数依次指向正式归档、既有证据、待核、待删除、原稿、第二份原稿。如下为虚构路径，实际使用时换成已授权的独立目录，未用的位置传短横线 `-`。禁止根目录互相嵌套。仅在可信的静态本地目录运行，不对不可信挂载、可变链接或共享写入目录运行。

```sh
python3 -B scripts/check_recordings.py archive evidence review hold raw backup < batch.json
```

输入为 UTF-8 JSON，最多 16 MiB。以下占位摘要需替换成对应文件的完整 SHA-256 小写十六进制值。所有路径均为各自根目录内用斜杠分隔的相对路径，不含跳转、盘符或符号链接。

```json
{
  "expected": 2,
  "sources": {"A": "音频摘要", "B": "音频摘要"},
  "items": [{
    "sha": "音频摘要", "decision": "keep", "place": "archive",
    "audio": "样布/C01.wav", "note": "样布/C01.md", "note_sha": "文稿摘要",
    "quality": "partial", "read": "excerpt", "reason": "保留批次色差反馈",
    "recovered": [2],
    "drafts": [
      {"part": 0, "raw": "C01.json", "backup": "C01.json", "sha": "初稿摘要"},
      {"part": 2, "raw": "C01-2.json", "backup": "C01-2.json", "sha": "补稿摘要"}
    ]
  }]
}
```

- `expected` 取自事先核定的来源数。来源键用独立代号，限字母、数字、短横线、下划线，最长 64 位。每种音频摘要在 items 只出现一次。缺件、在途不写成已验。未核齐全部来源时只报分批结果。
- `keep` 对应 archive 或 evidence，外部证据音频放 evidence，配套文稿放 archive。review 与 hold 的 decision 和 place 同名。除外部证据外，音频和 Markdown 同目录同主名。hold 另写 basis 为 no-value 或 user-override。后者表示本人明确把该批待核移入待删除，另写 previous 为 review 和 receipt 为可查授权代号，实际指令在私人凭据中核。
- `quality` 选 readable、partial、empty，`read` 表示可用文字通读 full、重点段 excerpt、未读 none。无有效文字选 empty 和 none。原稿用带状态的非空记录，空段如实写明。段 0 是整份原稿，recovered 列应有补稿的正整数段号，无补稿写空数组。每份稿件各核两个独立文件，跨设备备份另验。
- 输出仅含计数、问题行号和代码。退出码 0 仅代表声明的文件与清单通过，1 表示未通过。missing 为缺少整行的内容数，issues 的序号从 1 开始。checked 与 counts 只计行内通过的内容。有错误先修再汇总。kept 包含 archive 与 evidence。统计维度分别使用，不重复相加。
- 工具不扫描清单以外的多余文件，不验证授权真实性、音频可播放性、文稿是否忠实或价值取舍。另查库中多余件、来源身份、时间轴、原文、标签、链接、听验、恢复与原路径。只在[归档验收](recordings.md)相应步骤使用，绝不能据此授权清理。
