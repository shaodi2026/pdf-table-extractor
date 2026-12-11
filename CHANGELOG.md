# Changelog

## Unreleased

- 质量报告头新增判定计数（ok/near-blank/suspected-scan/vertical-text/rotated-page）与页库存断言：提取页数对文档声明 /Count，不一致报 inventory=MISMATCH 并警告（CI 可按计数变化失败，静默缩页不再无声）。测试增至 196 个。

## 1.0.0 - 2026-12-10

- 容错 PDF 读取：流扫描 + 前置字典解析，支持无压缩/FlateDecode/ASCIIHex/ASCII85；加密抛 PdfEncryptedError，非 PDF 抛 PdfFormatError，不支持过滤器记警告跳过、全不可解抛 PdfUnsupportedError。
- 内容流文本提取：Tj/TJ（大负调整插入空格）/'/"/Tm/Td/TD/T*/Tf/BT/ET，字面字符串转义与嵌套括号、十六进制与 UTF-16BE 解码，产出带坐标与字号的 TextFragment。
- 表格检测：y 容差行聚类、x 起点列聚类、同列多片段拼接、参差行补齐并保留原始宽度、表头启发式（含判定理由）、跨页同宽合并去重复表头。
- 数字解析：Decimal 千分位/货币/括号负数/尾随负号/百分比（默认除以 100）/中文万亿单位，非数字返回 None。
- 导出 CSV/JSON（numeric 模式含精确十进制回退）/Markdown（竖线与换行转义）；质量报告含空率、参差行、数字一致性与透明加权置信度。
- 内置最小 PDF 写入器（正确 xref、可选压缩）支撑示例与往返测试；CLI 含 sample/extract/tables/report 子命令。
- 182 个测试（含三组固定种子随机对照与错误路径）与 200 页/2,000 行性能基准。
