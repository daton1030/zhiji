# 离线录音批处理

只需看一段现成文字，可直接阅读。需要处理一批本地文件时，先核准来源、处理范围和私人输出位置。不要把材料放在技能、代码仓库、公共或自动同步目录。以下示例从技能根目录运行，替换各个路径。两条命令都不联网，不更改原件、真实待办、提醒或档案，不会移动或删除任何录音。

## 已有转写，直接清洗

[清洗与分类脚本](../scripts/triage_recordings.py) 只用 Python 3.10 以上标准库。可传完整批次文件，也可独立传一份 UTF-8 TXT、JSON 或 JSON 格式的 .asr。TXT 每行一段。JSON 可传下列数组或带 parts 的对象，duration 是选填的已知总秒数。旧式 [开始秒,原话] 缺结束时间会标疑点，不猜结束位置。

```json
{"parts":[[0,3,"嗯，我明天会发合同。"],[3,6,"不用再发合同了。"],[6,9,"退款还没收到。"]],"duration":9}
```

```sh
python3 -B scripts/triage_recordings.py /private/example.json /private/review-01.json
```

示例依次得到承诺、撤销和未结线索。核实是同一人的同一份合同，才能撤掉这项建议。退款要另核。脚本没有跨段自动销账，输出中的 reminder 始终为 false。用新文件名保存复筛，已有文件拒绝覆盖。

## 只有录音，先转成文字

[批量转写脚本](../scripts/transcribe_batch.py) 另需本机 FFmpeg、NumPy、sherpa-onnx 和已获准的 SenseVoice ONNX 模型及配套词表。模型和依赖不随包分发。可在已授权的隔离环境用 `python3 -m pip install numpy sherpa-onnx` 准备依赖，离线环境从已有安装包准备。首次运行前用合成短音确认可加载。没有模型时不把材料传给第三方。合成验证环境为 Python 3.12、sherpa-onnx 2.0.4、NumPy 2.5.5、FFmpeg 9.1。

```sh
python3 -B scripts/transcribe_batch.py /private/inbox /private/work --model /models/sensevoice/model.int8.onnx --tokens /models/sensevoice/tokens.txt --limit 2
```

标准输出只有生成的批次文件路径。用实际路径替换下例第一个参数，保留原文件名。首次小批核对后，去掉上面的 --limit 复用同一个工作目录，再用新的批次文件筛选。

```sh
python3 -B scripts/triage_recordings.py /private/work/batch-完整摘要.json /private/review-02.json
```

- 输入与输出用互不包含的本地目录。工作目录须私密、支持文件锁和硬链接，材料和模型路径应可信。不要同时启动多个写入者。递归处理 wav、m4a、mp3、aac、ogg、flac、amr、opus、aiff 的首条音轨。其他扩展名不计，另对来源账。跳过符号链接，把下载临时件、过新文件和处理中变化的文件单列，下载完成后再跑。
- 可选 --min-age 8 以秒为单位，合成测试可设为 0。--threads 2 控制识别线程，--ffmpeg 指定本地程序。--seconds 25 控制每段长度（1 至 60 秒），--overlap-ms 500 控制重叠，允许 0 至半段。--limit 限制本轮新增分段处理的不同录音数，默认 0 不限。已完成段只校验复用，仍会读原音、解码核对。
- sources 按相对路径保留来源，linked 表示已关联内容，另查解码和质量。deferred 是超出本次限额。records 以原始字节 SHA-256 为键，同名异件分开，相同内容只转一次。按模型和词表摘要、版本参数、原件摘要和采样范围等复用。中断后原命令续跑，单段缓存冲突时停该件，另用新目录补转，不覆盖旧稿。
- raw 和 mirror 逐段保存相互独立的同盘原始记录，逐件回读，仍需另核真正备份。parts 依次给出开始秒、结束秒、原文、质量、缓存名。duration 是已解码部分长度。核对来源标称时长与尾段，不能据此断言录音完整。全零样本跳过识别，弱信号、过短、空白、孤词、断音和解码失败均待核。未听清不等于没有发生。
- 两个脚本正常结束返回 0。有待核质量、缺件、分批未完成或空批时可返回 2 并保留可读结果。参数错误也可能返回 2，须以实际生成文件和错误信息为准。依赖、锁、文件冲突等错误先处理再重跑，勿把旧结果当新结果。

## 复核结果

逐条按 sources → records → segments 的 line、start、end 和 raw 回查。clean 只为阅读整理空白、部分填充词、重复标点和有时间重叠的相同边界，shared 可看省略的交界字。否定和责任以原话及前后文为准。issues 保留空段、时间缺口、来源错误等。失败处查原批次，清楚的其他段仍可核实。

按 group 先看经济利益、法律证据、破损遗失等优先项，再看各事项、推广和低信息。topics 按八个维度提供线索，可多选。clues 按原段和分句标出原话线索、候选状态和疑似推广。不要把关键词当成定案，也不要把重复分句算成多次承诺。需按[录音整理与验收](recordings.md)核实说话人、条件、后续与原话，另行确认保存和清理。正式归档后才用[归档核对工具](recording_check.md)，其输入格式与初筛报告不同。
