# pdf-table-extractor

[![Tests](https://github.com/shaodi2026/pdf-table-extractor/actions/workflows/tests.yml/badge.svg)](https://github.com/shaodi2026/pdf-table-extractor/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

**零依赖从文本型 PDF 里提取表格：容错流读取、带坐标的文本片段、行列聚类、Decimal 数字解析，导出 CSV/JSON/Markdown 并附质量报告。**

Zero-dependency PDF table extraction in pure Python: a tolerant stream-scanning reader (FlateDecode via zlib), positioned text fragments from content streams, row/column clustering, Decimal cell parsing (currency, percents, Chinese 万/亿 units), CSV/JSON/Markdown export, a per-table quality report, and a minimal PDF writer used for fixtures and roundtrip tests.

## 快速上手（3 步）

```bash
# 1. 生成示例 PDF（2 页发票式表格，FlateDecode 压缩）
PYTHONPATH=src python3 -m pdf_table_extractor sample --out sample.pdf

# 2. 提取表格为 Markdown（--merge 合并跨页同宽表格并去掉重复表头）
PYTHONPATH=src python3 -m pdf_table_extractor tables sample.pdf --format md --merge

# 3. 看质量报告（空单元格率、参差行、置信度）
PYTHONPATH=src python3 -m pdf_table_extractor report sample.pdf
```

也可以直接跑完整演示（生成 → 提取 → 合并 → 质量报告 → 数字解析）：

```bash
PYTHONPATH=src python3 examples/demo.py
```

## 示例输出（真实运行）

`PYTHONPATH=src python3 examples/demo.py` 的输出：

```text
pages=2 fragments=32 tables=2 merged_rows=7

--- merged table (Markdown) ---
| Item | Qty | Unit Price | Amount |
| --- | --- | --- | --- |
| Widget A | 12 | $10.50 | $126.00 |
| Widget B | 3 | $1,200.00 | $3,600.00 |
| Service fee | 1 | $25.00 | $25.00 |
| Discount | 1 | ($15.00) | ($15.00) |
| Widget C | 7 | $8.25 | $57.75 |
| Shipping | 1 | $9.99 | $9.99 |

--- quality report ---
pages=2 fragments=32 tables=1 rows=7 mean_confidence=1.00
page 0 chars=118 ink=0.55% fragments=20 rotated_fragments=0 rotation=0 verdict=ok
page 1 chars=60 ink=0.30% fragments=12 rotated_fragments=0 rotation=0 verdict=ok
table 0 page=0 rows=7 cols=4 header=yes empty=0.00% ragged=0 numeric_consistency=1.00 confidence=1.00

--- numeric parsing ---
$1,200.00 -> 1200.00
($15.00) -> -15.00
12.5% -> 0.125
3.5万 -> 35000.0
1.2亿 -> 120000000.0
N/A -> None
```

## 功能

| 功能 | 说明 |
| --- | --- |
| 容错 PDF 读取 | 扫描 `stream...endstream` 并读前置字典，不依赖 xref；支持无压缩、FlateDecode（zlib）、ASCIIHex、ASCII85；加密文档（`/Encrypt`）明确抛 `PdfEncryptedError`；非 PDF 抛 `PdfFormatError`；不支持的过滤器（如 DCTDecode/JBIG2Decode）记警告跳过，其余流照常处理，全部不可解时抛 `PdfUnsupportedError` |
| 内容流文本提取 | 解析 Tj/TJ（调整量 < -250 插入空格）/`'`/`"`/Tm/Td/TD/T*/Tf/BT/ET；字面字符串支持转义、八进制、嵌套括号；十六进制字符串与 UTF-16BE（含 BOM）解码；产出带 x/y/字号/页码的 TextFragment |
| 表格检测 | 行按 y 容差 `max(2, 0.5*字号)` 聚类；列按 x 起点聚类（间隔阈值 18pt 可调），同列多片段空格拼接；参差行补空并保留原始宽度；表头启发式（全文本 + 字号更大/正文含数字）并记录判定理由；跨页同宽合并、重复表头自动去重 |
| 数字解析 | 单元格转 Decimal：千分位、货币符号 $€£¥￥ 与元、括号负数 `(1,234)`、尾随负号、百分比（默认除以 100，`12.5% -> 0.125`，可切 raw）、中文单位万（×10^4）/亿（×10^8）；非数字返回 None 不抛错 |
| 导出 | CSV（标准 csv 模块、多表空行分隔）、JSON（可选 numeric 模式把数字单元格转 JSON 数字，超 float 精度时保留精确十进制字符串）、Markdown 管道表（转义竖线、换行转 `<br>`，无表头时生成 col1..colN） |
| 质量报告 | 每表空单元格率、参差行数、数字一致性、置信度（表头 0.3 + 一致性 0.3 + 完整性 0.2 + 矩形度 0.2，公式透明）；每页另报数字：页码、提取字符数、墨迹覆盖占比（图片放置面积加字形墨迹估算除以页面积）、旋转片段数与页旋转角，判定分 ok / suspected-scan（墨迹≥2% 且字符<50）/ partial-extraction（墨迹≥2% 且每单位墨迹字符数<1000）/ sparse-text（字符<50 且墨迹 0.2%–2%）/ vertical-text / rotated-page / near-blank（墨迹<0.2%），夹具实测表见 benchmarks/page-guard-fixtures.md，数字常驻使阈值可审计；纯图片页也计为页不再静默丢弃；报告头另报判定计数与页库存断言（提取页数对文档声明 /Count，不一致标 MISMATCH 并警告）；文本与 JSON 两种渲染，含读取警告 |
| 内置 PDF 写入器 | 生成结构合法的 PDF 1.4（Helvetica、Tm 定位、正确 xref 偏移、可选压缩）；用于示例、基准与往返测试：写入 → 读取 → 提取可还原单元格。写入器面向 ASCII+Latin-1（Helvetica 无中文字形），读取器支持 UTF-16BE，中文数字单位在解析层测试 |
| CLI 子命令 | `sample`（生成示例 PDF）、`extract`（逐页文本行）、`tables`（--format csv/json/md、--merge、--numeric）、`report`（质量报告，--json）；错误以非零码退出并在 stderr 给明确信息 |
| 零依赖 | 仅 Python 标准库，Python 3.11+；可直接 `PYTHONPATH=src` 运行，也可按 `pyproject.toml` 安装（入口 `pdf-tables`） |

## 性能基准（本机实测 2026-12-10）

`PYTHONPATH=src python3 benchmarks/bench.py` 用内置写入器生成 200 页合成 PDF（每页 10 行数据，共 2,000 行，118,667 字节，FlateDecode 压缩），跑解析 + 表格检测 + 导出 + 质量报告全流程，本机实测：

| 阶段 | 耗时（秒） |
| --- | ---: |
| 解析 + 文本提取 parse_extract | 0.514 |
| 表格检测 + 跨页合并 table_detect | 0.202 |
| 导出 CSV+JSON+Markdown export | 0.040 |
| 质量报告 report | 0.130 |
| 合计 total | 0.886 |
| 吞吐 | 2,258 行/秒 |

同一次运行的结果：`fragments=8800 tables=200 merged_rows=2001 mean_confidence=1.00`。数字随机器负载浮动，复跑命令即可复现同量级结果。

## Python API

```python
from pdf_table_extractor import read_pdf, detect_tables, export_tables, parse_decimal

document = read_pdf("invoice.pdf")            # 加密/非 PDF 在此抛 PdfError 子类
tables = detect_tables(document.pages)        # 每页一个 Table（rows 已补齐成矩形）
print(export_tables(tables, "md"))            # 或 "csv" / "json"
print(parse_decimal("$1,200.00"))             # Decimal('1200.00')
print(parse_decimal("3.5万"))                  # Decimal('35000.0')
```

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

共 198 个测试，全部通过。新增每页扫描守卫测试（手写独立 PDF 夹具：扫描图片页、/Rotate 页、竖排文字页、近空白 logo 页四类分开夹具）；守卫在既有语料 203 页上实测触发 suspected-scan 0 次（202 页 ok、1 页 near-blank 为 18 字符小表夹具）。包含三组随机对照（固定种子）：行聚类 vs 传递闭包朴素分组对照、数字解析 vs Decimal 格式化回解析对照、随机表格写入 → 读取往返对照；另有加密、非 PDF、不支持过滤器、损坏压缩流等错误路径测试。

## 与同类工具的差异

- 与 tabula / camelot 相比：它们依赖 Java 运行时或一串原生/第三方依赖（camelot 还需要 Ghostscript 等），表格判定策略更丰富（线框检测、网格推断），能处理更多复杂版式；本工具零依赖、单文件可跑，代价是不做线框检测，靠文本坐标聚类，无框线但列对齐的表格是主场。
- 与 pdfplumber 相比：pdfplumber 基于 pdfminer，功能全面（字符级坐标、线条、曲线、表格策略可调），是生态里更成熟的选择；本工具只用标准库，适合不能装依赖的环境（受限 CI、离线机器、嵌入式脚本），并额外提供 Decimal 数字解析（含万/亿与括号负数）、质量置信度报告和可往返的写入器。
- 与商业 OCR/文档 AI 服务相比：本工具不联网、不上传文件，完全本地确定性运行；扫描件和图片型 PDF 不在能力范围内（见下方诚实边界）。

## 诚实边界（适用范围）

- 只处理文本型 PDF：文字必须以内容流文本算子存在；扫描件、图片型 PDF 需要 OCR，本工具不做。
- 加密 PDF 直接报错（`PdfEncryptedError`），不尝试解密；密码保护的文档请先用正规工具解密。
- 列检测基于 x 起点聚类：列起点对齐的表格效果好；自由排版、竖排文字、旋转文字不处理；跨列合并单元格会落在最左列、被覆盖列为空，质量报告会以空单元格率和置信度反映。
- 复杂字体编码（自定义 CMap、Type3、CID 字体缺 ToUnicode）可能导致文本乱码；UTF-16BE 十六进制字符串与 Latin-1 可正确解码。
- 页序按内容流在文件中的出现顺序判定（容错扫描路线），极少数乱序存放内容流的 PDF 可能页序不准。

## FAQ

**问：百分比 `12.5%` 解析成 0.125 还是 12.5？**
答：默认除以 100 得到真分数 0.125，可直接参与运算；传 `percent_mode="raw"` 可保留 12.5。两种口径都有测试锁定。

**问：PDF 里有图片流（DCTDecode）会不会让整个提取失败？**
答：不会。不支持的流记为警告并跳过，其余文本流照常提取；只有当没有任何内容流可解时才抛 `PdfUnsupportedError` 并在信息里列出原因。

**问：表格跨多页、每页重复表头，怎么处理？**
答：`tables --merge`（或 API 的 `merge_tables`）会把列数相同的相邻表合并，并去掉后续页与首表头相同的重复行；列数不同的表保持独立。

**问：单元格里有竖线或换行，Markdown 导出会不会破表？**
答：不会。竖线转义为 `\|`，换行转 `<br>`，反斜杠先转义；CSV 走标准 csv 模块引号规则，JSON 走标准转义。

**问：置信度是怎么算的，可信吗？**
答：透明加权：有表头 0.3 + 数字一致性 0.3（每列数字/文本越统一越高）+ 完整性 0.2×(1-空率) + 矩形度 0.2×(1-参差率)。它是启发式指标，报告同时给出原始空率与参差行数，建议低分表格人工复核。

**问：写入器能写中文吗？**
答：写入器用内置 Helvetica（无中文字形），面向 ASCII+Latin-1；读取器支持 UTF-16BE（含 BOM）十六进制字符串，中文数字单位万/亿在数字解析层完整支持并有测试。

**问：需要安装第三方包或联网吗？**
答：不需要。仅 Python 3.11+ 标准库，离线可跑；`PYTHONPATH=src` 即可运行全部功能与测试。

## 许可证

MIT，见 [LICENSE](LICENSE)。
