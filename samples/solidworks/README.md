# SolidWorks 原始工程样例

本目录存放用于生成 `api_json/` 审图输入的原始 SolidWorks Pack and Go 工程包。

## 文件

| 文件 | 说明 |
|---|---|
| `汉德测试.zip` | 包含工程图、装配体、零件、说明书和商标图源文件的完整测试工程 |

工程包信息：

- 压缩包大小：约 191 MB。
- 有效工程文件：200 个，其中包含 6 个 `.SLDDRW`、56 个 `.SLDASM`、136 个 `.SLDPRT`、1 个 `.docx` 和 1 个 `.dwg`；其余 ZIP 条目是 macOS 元数据。
- 解压后大小：约 195 MB。
- SHA-256：`811940e14c82a7d389956734bcebfaf94d43798c9342aae0746bb61d067d7407`。

## 使用方式

1. 在安装并激活 SolidWorks 的 Windows x64 工作站上完整解压 `汉德测试.zip`。
2. 不要只复制单个 `.SLDDRW`；必须保留其引用的 `.SLDASM` 和 `.SLDPRT`。
3. 使用项目中的 [`../../tools/SolidWorksExtraction-2023-x64-20260903/README.md`](../../tools/SolidWorksExtraction-2023-x64-20260903/README.md) 执行提取。
4. 将生成的 `*_api.json`、`*_spatial.json` 和 `*_api.pdf` 放入项目 `api_json/`，或通过 `DATA_DIR` 指向单独输出目录。

此压缩包包含大于 100 MB 的单个 SolidWorks 文件，不适合直接提交到普通 GitHub 仓库。需要版本化时应使用 Git LFS 或独立制品存储。
