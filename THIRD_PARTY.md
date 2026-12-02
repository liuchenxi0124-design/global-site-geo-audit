# 第三方组件

源码包列出以下直接依赖，由 pip 安装。仓库不分发这些组件、浏览器或系统字体的二进制文件。依赖的具体版本见 `requirements.txt`。下表基于对应版本的 Python distribution metadata；重打包为可执行程序时，应另行检查实际捆绑的间接依赖、原生库、浏览器与声明文件。

| 包 | 用途 | 直接依赖的许可 | 来源 |
| --- | --- | --- | --- |
| python-docx | 从空白文档创建双语报告 | MIT | [python-docx](https://github.com/python-openxml/python-docx/blob/master/LICENSE) |
| lxml | 解析 HTML 与 XML | BSD-3-Clause | [lxml](https://github.com/lxml/lxml/blob/master/LICENSE.txt) |
| Protego | 读取 robots.txt 规则 | BSD-3-Clause | [Protego](https://github.com/scrapy/protego/blob/master/LICENSE) |
| Playwright | 与本机 Chromium 类浏览器通信 | Apache-2.0 | [Playwright for Python](https://github.com/microsoft/playwright-python/blob/main/LICENSE) |
| Pillow | 检查截图 | MIT-CMU | [Pillow](https://pillow.readthedocs.io/en/stable/about.html#license) |

网页抓取的正文与图片、用户导入的回答、外部引文等内容各自适用来源方的授权。可选 OpenAI 调用使用操作人的 API 账户。本项目源码采用 [MIT 许可证](LICENSE)。
