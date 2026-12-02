# Site Atlas · Global Site GEO Audit

输入公开官网网址，在本机生成中英文 Word 诊断报告和逐页证据 CSV。工具检查网站向搜索和 AI 产品提供的公开信息，也可以把实际回答样本与网站检查结果放进同一份报告。

Site Atlas crawls the public pages of a website, checks technical signals relevant to AI search, and exports editable Chinese and English reports with a page-by-page evidence ledger. It runs on your computer. An API key is optional.

![Site Atlas 全球官网 GEO 诊断工作台，左侧新建诊断，右侧查看结果和下载文件](workbench.png)

## 启动

已在 Windows 的 Python 3.12 和 3.14 上验证。以下命令以 Python 3.14 为例。首次安装需要联网下载依赖。在源码目录运行以下 PowerShell 命令。

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py --web
```

macOS 或 Linux 可在安装 Python 3.14 后使用下列命令。系统浏览器可用性与操作系统有关。

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py --web
```

浏览器会打开 Site Atlas 本机工作台。在「新建诊断」中填写官网网址，提交后可在「诊断结果」查看进度和下载文件。如果浏览器没有自动打开，可复制终端显示的临时地址。每次启动会生成新的访问地址。默认输出目录是用户主目录下的 `Documents/Global Site Audits`。

## 诊断与输出

输入官网首页或地区入口，例如 `https://example.org/`。工具会读取 robots.txt、公开站点地图和范围内的链接，直到没有新的可检查地址。开启浏览器对照时，也会发现渲染后出现的链接。未公开、未链接、禁止访问和请求失败的页面无法据此确认。任务完成后可在网页下载两个 Word 文档和 CSV。

报告覆盖五个维度，包括结构化数据、内容可读性、可引用内容、品牌可信依据和抓取基础。综合分需要足够的可验证证据。每个结果目录保存本次采集的证据；无法获得可读正文时，输出双语访问记录和尝试清单。实际运行时生成的网页截图、网站内容、AI 回答和报告由操作者保存在本机。

无需浏览器渲染时，直接使用命令行。

```sh
python app.py --url https://example.org/ --no-render --out reports
python app.py --url https://example.org/ --market en-US --screenshots --out reports
```

渲染使用本机安装的 Chrome、Chromium 或 Edge。工具会在常见位置查找浏览器；也可以用环境变量 `GEO_BROWSER_PATH` 指定浏览器可执行文件。缺少浏览器时仍提供 HTML 检查，报告的数据源会反映实际可用的证据。

## 回答样本

可选的 UTF-8 CSV 包含以下表头。仅导入与被测网站同域的记录。`observed_at` 使用 ISO 日期或日期时间。`citation_url` 可为空，多条引文用 `|` 分隔。

```csv
target_url,platform,market,language,question,observed_at,answer,citation_url
```

基础诊断在本地处理，无需服务商密钥。勾选 OpenAI API 选项后会将填写的问题及市场发送给 OpenAI，调用一次带网页搜索的 Responses API，按使用账户的费率计费。配置环境变量 `OPENAI_API_KEY` 和支持网页搜索的模型 ID `GEO_OPENAI_MODEL`；命令行也可以用 `--api-question` 启用。每个平台的真实表现取决于观察到的回答和引用。robots.txt 只提供网站公开声明的访问信息。

## 验证

```sh
python -m unittest discover -s tests
```

测试使用内置合成网页，通过命令行和网页共用的诊断入口生成双语 Word 与 CSV。测试不向网站或模型服务发送请求。

## 许可

项目源码采用 MIT 许可证，版权所有 © 2026 liuchenxi0124-design。使用、修改和分发时请保留版权及许可声明。[MIT 许可证全文](LICENSE) · [第三方依赖许可](THIRD_PARTY.md)
