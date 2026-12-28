# 拼写背单词（Anki 只读导出）

## 项目说明
一个「给意思我自己拼」的静态背单词 App。前端读取 `cards.json`，按牌组显示释义，用户输入拼写，系统判对错、显示正确答案、错词重练、连对计分与进度记录。底层数据来自用户自己的 Anki 卡组，导出脚本只读，不回写 Anki。

## 功能
- 三语切换：英语（雅思）、韩语（TOPIK）、日语（JLPT），另含韩语句子听写/拼句牌组。
- 给释义自己拼：英文忽略大小写与多余空格；韩语/日语去空格精确匹配；日语接受汉字或假名任一。
- 判题反馈：正确/错误、显示正确答案、错词本轮末尾重练。
- 计分与连对：连对计数、本轮得分、进度条。
- 本地记录：`localStorage` 保存成绩与错词，不回写 Anki。
- 手机适配与深色模式。
- 开源：GPL-3.0。

## 快速开始
1. 准备只读的 Anki collection 路径（用占位符替换）：
   ```bash
   export ANKI_COLLECTION="/path/to/collection.anki2"
   python3 export_anki.py --collection "$ANKI_COLLECTION" --out cards.json
   ```
   也可直接：
   ```bash
   python3 export_anki.py --collection /path/to/collection.anki2 --out cards.json
   ```
   可选 `--media-dir /path/to/collection.media`：只记录音频文件名，不复制媒体文件。
2. 启动静态服务器，或直接打开 `index.html`：
   ```bash
   python3 -m http.server 8000
   ```
   浏览器访问 `http://localhost:8000/`（或直接打开 `index.html`）。
3. 在页面中导入 `cards.json`。

## 字段映射表（四牌组实测字段）
| 输出牌组 | Anki notetype | 映射 |
| --- | --- | --- |
| `en` 雅思英语 | `Class_ielts` | `Word`→`word`，`UK`→`phonetic`，`JianMin`→`meaning` 并尽量提取 `pos`，`LiJu`→`example`（取第一句英文），`Audio`→`audio` |
| `ko` 韩语词汇 | `Korean Vocab` | `Korean`→`word`，`English`→`meaning`，`Hanja`→`phonetic`（汉字提示），`Example Sentence`→`example`，`Audio`→`audio` |
| `ko_sentence` 韩语句子 | `Korean Sentence` | `Korean`→`word`（去尾句号），`Translation`→`meaning`，`Notes`→`example`，`Audio`→`audio` |
| `ja` 日语JLPT | `eggrolls-JLPT10k-v3.5` | `VocabKanji`→`word`，`VocabFurigana`→`alt`/`phonetic`，`VocabDefSC`→`meaning`，`VocabPoS`→`pos`，`SentKanji1`→`example`，`VocabAudio`→`audio` |

清洗规则：去除 HTML 标签、`&nbsp;` 等实体，跳过 `word` 或 `meaning` 为空的卡。`audio` 只保存文件名，例如 `_activate.wav`。

## 判题规则
- 英文：忽略大小写、首尾空格，多个空格归一后比较。
- 韩语/日语：去掉所有空格后精确匹配。
- 日语：`word`（`VocabKanji`）或 `alt` 数组中的 `VocabFurigana` 任一匹配即正确。
- 错词：进入本轮重练队列，在本轮末尾重新出现。
- 计分：连对计数与得分；进度条显示本轮完成度。
- 记录：成绩与错词保存在浏览器 `localStorage`，不回写 Anki。

## 数据隐私
- 个人 Anki `collection.anki2`、媒体目录、`cards.json` 不打包进开源仓库。
- 建议将 `cards.json`、`collection.anki2`、`collection.media/` 加入 `.gitignore`。
- 仓库不包含任何密钥、token、个人地址或硬编码路径；示例均使用占位符。
- 导出脚本以 SQLite 只读模式打开 collection，不修改数据、不回写评分。

## 开源许可
本项目以 GPL-3.0 许可开源，详见 `LICENSE`。分发或修改请遵守 GPL-3.0 条款。

## 扩展：导入自有词表 JSON
前端消费统一 JSON 格式。可手工或用自己的脚本生成，至少包含 `decks` 及对应牌组的 `cards` 数组：

```json
{
  "generated_at": "2025-01-01T00:00:00Z",
  "decks": {
    "en": {
      "label": "自定义英语",
      "cards": [
        {
          "id": "custom-en-1",
          "word": "activate",
          "meaning": "vt. 使活动",
          "pos": "vt.",
          "phonetic": "[ˈæk.tɪ.veɪt]",
          "example": "The new policy will activate next month.",
          "audio": "_activate.wav"
        }
      ]
    },
    "ko": {"label": "自定义韩语", "cards": []},
    "ja": {
      "label": "自定义日语",
      "cards": [
        {
          "id": "custom-ja-1",
          "word": "高校",
          "alt": ["こうこう"],
          "meaning": "高中",
          "pos": "名",
          "phonetic": "こうこう",
          "example": "高校に通っています。",
          "audio": ""
        }
      ]
    },
    "ko_sentence": {"label": "自定义韩语句子", "cards": []}
  }
}
```

字段说明：`id`、`word`、`meaning` 必填；`pos`、`phonetic`、`example`、`audio` 可选；日语用 `alt` 数组提供可接受拼写；`audio` 只写文件名，不写绝对路径。
