# 本项目基于 PIME 移植原苹果 Mac 系统上 [哈利路亚英文输入法](https://github.com/dongyuwei/hallelujahIM) 到 Windows 平台上。

# 哈利路亚英文输入法
![Platform:windows](https://img.shields.io/badge/platform-windows-blue)
![github actions](https://github.com/dongyuwei/Hallelujah-Windows/actions/workflows/ci.yaml/badge.svg)
[![Build status](https://ci.appveyor.com/api/projects/status/ch2ojcgq10gk3622?svg=true)](https://ci.appveyor.com/project/dongyuwei/hallelujah-windows)
[![GitHub downloads](https://img.shields.io/github/downloads/dongyuwei/Hallelujah-Windows/total?label=Downloads&labelColor=27303D&color=0D1117&logo=github&logoColor=FFFFFF&style=flat)](https://github.com/dongyuwei/Hallelujah-Windows/releases)

哈利路亚英文输入法 是一款智能英语输入法。其特性如下：

1. 离线词库较大较全，词频精准。参见 Google's [1/3 million most frequent English words](http://norvig.com/ngrams/count_1w.txt).
2. 内置拼写校正功能。不用担心拼写错误，能记住大概字形、发音，本输入法就会自动显示最可能的候选词。
3. 即时翻译功能(显示音标，及英文单词的中文释义)。
4. 支持按拼音来输出对应英文。如输入`suanfa`，输入法会候选词中会显示 `algorithm`。
5. 支持按英文单词的模糊音来输入。 如输入 `kerrage` 可以得到 `courage` 候选词，也可以输入 `aosome` 或者 `ausome` 来得 `awesome` 候选词。
6. 具备 Text-Expander 功能。本输入法会自动读取用户目录下的 `C:\Users\<user>\hallelujah.json` 文件，例如 `{"yem":"you expand me"}`，输入 `yem` 时首选就是 `you expand me`。值也可以写成字符串数组提供多个候选，如 `{"todo":["fix [bug] now","fix issue"]}`。修改并保存该文件后会按文件修改时间自动热加载，无需重启输入法进程；JSON 解析失败时会保留上一份有效配置并写警告日志。匹配时不区分缩写大小写，按原文本整串上屏（包含 `[` 等符号也不会被截断）。
7. 选词与上屏方式：数字键 `1`~`9` 选当前页的对应候选、`Space` 空格键提交当前高亮候选，二者都会在末尾附加一个空格；`Enter` 回车键提交当前高亮候选但不附加空格；`Esc` 取消当前组合并关闭候选窗，不上屏未提交内容；`Backspace` 逐字删除组合串。翻页：候选池最多合并去重后保留 50 个候选（按前缀、自定义短语、原文、纠错/模糊音/拼音顺序排列，不足 50 按实际数量分页），每页 9 个（受数字选词键 `1`~`9` 数量限制，与 PIME `cinbase` 一致在 Python 侧切片分页）；`PageDown`/`PageUp` 整页向下/向上翻页（光标落在目标页第 1 项，到首末页不循环），按 `Up`/`Left` 或 `Down`/`Right` 移动高亮光标，越过当前页边界时自动翻到相邻页（向上跨页落在上一页最后一项、向下跨页落在下一页第一项，到全局首尾不循环）。修改输入串或提交后页码自动回到第 1 页。组合中按 `0` 或超出当前页候选数量的数字键时，会把该数字追加到当前高亮候选后一起提交，不会丢弃已输入内容；未在组合状态时数字键和翻页键直接交给应用程序输入。组合中按 `Ctrl+C/V/X` 等 `Ctrl` 组合键或 `Alt` 组合键不会拦截，直接交给应用程序处理。
8. 用户可以按 ``` ctrl + ` ``` 组合键（或点击语言栏上的 `IPA` 切换按钮）来隐藏/显示 IPA 音标和单词翻译，该设置在同一个后端进程内跨应用共享。空闲未输入时按 ``` ctrl + ` ``` 只切换显示设置，不会弹出候选窗。 User can toggle the IPA and translation with ``` ctrl + ` ``` key combination or the `IPA` language bar button.

# 下载安装

-   https://github.com/dongyuwei/Hallelujah-Windows/releases/latest

# 注意事项
> [!WARNING]
> 必须要允许 `C:\Program Files (x86)\PIME\PIMELauncher.exe` 这个程序**开机自启动**，它是PIME守护进程。
  
## Build and compile with Visual Studio

1. 安装 cmake（`build.bat` 已自动设置环境变量 `CMAKE_POLICY_VERSION_MINIMUM=3.5`，兼容新版 CMake 4.x 与本项目的旧版声明）
2. 项目根目录下执行 ./build.bat
3. 使用 NSIS 构建 install exe 文件：
    1. Compile NSI scripts
    2. File -> Load script... -> installer/installer.nsi
4. CI 构建见 `.github/workflows/ci.yaml`：`build` job 运行 Python 单元测试与 IPC smoke test、C++ 编译和 NSIS 打包；`release` job 在 push 到 `master` 时自动发布 Release（标题为最新提交信息，正文列出上一 tag 以来的提交列表；仅改 `*.md` 或指定许可/说明文档时不触发 push 和 PR 流水线）。AppVeyor（`appveyor.yml`，只构建测试与打包产物，不发布 Release）也通过 `skip_commits.files` 跳过纯文档提交的 push 构建

## 运行 Python 测试（支持 Windows / macOS / Linux）

测试位于根目录 `tests/`，不依赖 Windows 桌面环境，也不写真实用户目录：

- `tests/test_hallelujah.py`：查词引擎（前缀/拼音/模糊音/纠错合并、只读数据库、Text-Expander 热加载与异常容错）和按键状态机（通过基类 `handleRequest` 断言返回的 reply）。
- `tests/test_hallelujah_ipc.py`：启动真实 `python/server.py` 子进程，按 PIME 协议（`<client_id>|<json>` → `PIME_MSG|<client_id>|<json>`）走 stdin/stdout 做端到端 smoke test，覆盖多客户端共享引擎、停用后连接仍可用、Text-Expander 热加载与协议纯净性。

一键运行（推荐，macOS 和 Windows 通用）：

```bash
./test.sh        # 若克隆后无执行权限（Permission denied），运行 bash test.sh 即可
```

`test.sh` 按系统自动选择解释器：Windows（Git Bash / MSYS / Cygwin）直接使用仓库内置的 `python/python3/virtualenv/Scripts/python.exe`；macOS / Linux 使用项目内 `.venv/bin/python`（若 `.venv` 不存在会自动用本机 `python3.12`/`python3.11`/`python3.13`/`python3` 创建并安装 `requirements.txt`，`.venv/` 已在 `.gitignore` 中忽略）。后续重复执行不会重复安装依赖。

如果不用脚本，也可以手动在 macOS / Linux 上执行：

```bash
.venv/bin/python -m unittest discover -s tests -p "test_hallelujah*.py" -v
```

Windows CI 使用仓库内置虚拟环境解释器执行同一命令：`.\python\python3\virtualenv\Scripts\python.exe -m unittest discover -s tests -p "test_hallelujah*.py" -v`。

### Python 层代码结构与词库约定

- `python/input_methods/hallelujah/engine.py`：纯查词引擎 `HallelujahEngine`，不依赖 TSF/Windows 环境变量；返回结构化 `Candidate(commit_text, display_text, source)`，把上屏文本与候选窗显示文本分离。SQLite 以 `mode=ro&immutable=1` 只读直连安装目录词库，不复制 DB、不生成 `-wal`/`-shm` 文件。前缀和纠错建议结果使用有界 `lru_cache` 缓存；释义按单词做有界 `OrderedDict` 缓存（最多 4096 词，每次只把未命中单词合并成一次 `IN` 批量查询，未收录词也缓存空值）；当前缀匹配已填满目标候选池（引擎默认 9 个，输入法实例使用 `POOL_LIMIT`=50 个）时不再计算后续纠错/模糊音建议（结果与全量合并截断完全一致）。引擎创建后会启动一个后台守护线程（使用自己独立的只读 sqlite 连接）异步预热 `a`~`z` 26 个单字母前缀的词频前 50（`POOL_LIMIT`）结果（存入固定 26 键的 `self._prefix_warm_results` 字典，实测对象总占用约 72.6 KiB，前台未命中或请求超过预热条数时回退正常 SQL 查询而不阻塞等待）。`Speller`、`FuzzySoundex` 和模糊音 JSON 词典延迟到首次真正需要纠错/建议时才加载，因此引擎 `__init__` 本身不解析大 JSON，实测初始化和 Python 分配峰值都接近零开销。词库只在首次创建引擎时懒加载一次，由同进程内所有输入法实例共享（不要在单个实例 `onDeactivate` 时关闭共享连接）。
- `python/input_methods/hallelujah/ime_hallelujah.py`：PIME `TextService` 薄适配层，只负责按键分发、候选光标、分页切片和 reply 组装。PIME 的 C++ 候选窗要求 `candidateList` 数量不超过 `selKeys` 数量（`PIMETextService.cpp` 有 `assert(candidates_.size() <= selKeys_.size())`），所以完整候选池（最多 50 个 `Candidate`）保存在 Python 的 `self._all_candidate_items` 中，每次只把当前页最多 9 条 `display_text` 传给 `setCandidateList`。
- 词库 schema（`words` + `cedict_pinyin` 两张表，`word` 与 `pinyin` 均为主键索引，无冗余 `idx_word`）与 Mac 端 `hallelujahIM` 的 v3 schema 对齐，`PRAGMA journal_mode=DELETE`、`user_version=3`。拼音词条存于 `cedict_pinyin` 表（主键索引查询），运行时不再加载 `cedict.json` 进内存（节省约 57 MB Python 常驻对象）。
- 运行时随安装包分发的词库文件在 `python/input_methods/hallelujah/dict/` 下（`words_with_frequency_and_translation_and_ipa.sqlite3` 和 `fuzzy_soundex_encoded_words.json`），运行时不会修改它们；安装包打包时已排除 `__pycache__`、`*.pyc` 和 sqlite sidecar 文件。
- 拼音源文件 `cedict.json` 放在仓库根目录 `dictionary/` 下（只作构建输入，**不打包进安装包**）。修改拼音数据后执行 `python3 dictionary/build-sqlite.py` 重新构建运行时 DB（自动导入 `cedict_pinyin`、去 `idx_word`、`VACUUM` 并保持 `journal_mode=DELETE` 与 `user_version`；脚本可重复执行）。

## DeepWiki
https://deepwiki.com/dongyuwei/Hallelujah-Windows

## 更好的 IPC 架構

https://github.com/EasyIME/forum/issues/11

## 开发(reload ime service)

参考： https://github.com/EasyIME/PIME/issues/50
已经安装的输入法，如果需要修改生效，则结束 node 或者 python 进程即可，会自动重启新进程（在任务管理器在可以查看进程的 pid 发生了变化）。

## Log 日志（win 11 中可按 Win+R 输入 `%LocalAppData%\PIME\Log` 打开）

`C:\Users\<user>\AppData\Local\PIME\Log\PIME-hallelujah.log`（单文件达到 10 MB 自动轮转，保留 7 天）

## pip install packages
- I use Python 3.11.1
-   python/python3/virtualenv/Scripts/python.exe -m pip install -U pyphonetics
-   python/python3/virtualenv/Scripts/python.exe -m pip freeze > requirements.txt
-   python/python3/virtualenv/Scripts/python.exe -m pip install -r requirements.txt

## AI 使用政策 / AI Usage Policy

本项目作者**未授权 Anthropic, PBC 及其关联公司——包括 Claude 系列模型、ClaudeBot / Claude-Web 等爬虫与训练管线——对本仓库内容进行访问、采集、抓取、索引、用于模型训练 / 微调 / 蒸馏、评测或基准测试**。作者明确反对 Anthropic 的所作所为；本声明同时构成对文本与数据挖掘（TDM）的保留声明（机器可读版本见根目录 [ai.txt](ai.txt)）。

本项目基于 LGPL 许可的 PIME 框架：依据 LGPL 已获得的复制、修改与再分发权利不因本声明而改变；本声明表达作者立场，并就作者原创部分（作者贡献的移植与扩展代码）构成"未授予相关同意"的意思表示。

The author of this project has **NOT granted Anthropic, PBC or its affiliates—including Claude models, ClaudeBot / Claude-Web crawlers, and training pipelines—any right to access, crawl, index, ingest, train / fine-tune / distill on, evaluate, or benchmark this repository**. The author objects to Anthropic's practices; this statement also constitutes a text-and-data-mining (TDM) reservation (machine-readable version in [ai.txt](ai.txt) at the repo root).

This project builds on the LGPL-licensed PIME framework: rights already granted under LGPL are not affected by this statement. It expresses the author's position and records the author's non-consent with respect to the author's own contributions (the porting and extension code authored by the author).

# 以下为 PIME 原项目文档

Implement input methods easily for Windows via Text Services Framework:

-   LibIME contains a library which aims to be a simple wrapper for Windows Text Service Framework (TSF).
-   PIMETextService contains an backbone implementation of Windows text service for using libIME.
-   The python server part requires python 3.x and pywin32 package.

All parts are licensed under GNU LGPL v2.1 license.

# Development

## Tool Requirements

-   [CMake](http://www.cmake.org/) >= 3.0
-   [Visual Studio 2019](https://visualstudio.microsoft.com/vs)
-   [git](http://windows.github.com/)

## How to Build

-   Get source from github.

        git clone https://github.com/EasyIME/PIME.git
        cd PIME
        git submodule update --init

-   Use the following CMake commands to generate Visual Studio project.

        cmake -G "Visual Studio 16 2019" -A Win32 <path to PIME source folder>
        cmake -G "Visual Studio 16 2019" -A x64 <path to PIME source folder>

-   Open generated project with Visual Studio and build it.

## TSF References

-   [Text Services Framework](http://msdn.microsoft.com/en-us/library/windows/desktop/ms629032%28v=vs.85%29.aspx)
-   [Guidelines and checklist for IME development (Windows Store apps)](http://msdn.microsoft.com/en-us/library/windows/apps/hh967425.aspx)
-   [Input Method Editors (Windows Store apps)](http://msdn.microsoft.com/en-us/library/windows/apps/hh967426.aspx)
-   [Third-party input method editors](http://msdn.microsoft.com/en-us/library/windows/desktop/hh848069%28v=vs.85%29.aspx)
-   [Strategies for App Communication between Windows 8 UI and Windows 8 Desktop](http://software.intel.com/en-us/articles/strategies-for-app-communication-between-windows-8-ui-and-windows-8-desktop)
-   [TSF Aware, Dictation, Windows Speech Recognition, and Text Services Framework. (blog)](http://blogs.msdn.com/b/tsfaware/?Redirected=true)
-   [Win32 and COM for Windows Store apps](http://msdn.microsoft.com/en-us/library/windows/apps/br205757.aspx)
-   [Input Method Editor (IME) sample supporting Windows 8](http://code.msdn.microsoft.com/windowsdesktop/Input-Method-Editor-IME-b1610980)

## Windows ACL (Access Control List) references

-   [The Windows Access Control Model Part 1](http://www.codeproject.com/Articles/10042/The-Windows-Access-Control-Model-Part-1#SID)
-   [The Windows Access Control Model: Part 2](http://www.codeproject.com/Articles/10200/The-Windows-Access-Control-Model-Part-2#SidFun)
-   [Windows 8 App Container Security Notes - Part 1](http://recxltd.blogspot.tw/2012/03/windows-8-app-container-security-notes.html)
-   [How AccessCheck Works](http://msdn.microsoft.com/en-us/library/windows/apps/aa446683.aspx)
-   [GetAppContainerNamedObjectPath function (enable accessing object outside app containers using ACL)](http://msdn.microsoft.com/en-us/library/windows/desktop/hh448493)
-   [Creating a DACL](http://msdn.microsoft.com/en-us/library/windows/apps/ms717798.aspx)

# Install

-   Copy `PIMETextService.dll` to C:\Program Files (X86)\PIME\x86\.
-   Copy `PIMETextService.dll` to C:\Program Files (X86)\PIME\x64\.
-   Copy the folder `python` to `C:\Program Files (X86)\PIME\`
-   Copy the folder `node` to `C:\Program Files (X86)\PIME\`
-   Use `regsvr32` to register `PIMETextService.dll`. 64-bit system need to register both 32-bit and 64-bit `PIMETextService.dll`

        regsvr32 "C:\Program Files (X86)\PIME\x86\PIMETextService.dll" (run as administrator)
        regsvr32 "C:\Program Files (X86)\PIME\x64\PIMETextService.dll" (run as administrator)

-   NOTICE: the `regsvr32` command needs to be run as Administrator. Otherwise you'll get access denied error.
-   In Windows 8, if you put the dlls in places other than C:\Windows or C:\Program Files, they will not be accessible in metro apps.

# Uninstall

-   Use `regsvr32` to unregister `PIMETextService.dll`. 64-bit system need to unregister both 32-bit and 64-bit `PIMETextService.dll`

        regsvr32 /u "C:\Program Files (X86)\PIME\x86\PIMETextService.dll" (run as administrator)
        regsvr32 /u "C:\Program Files (X86)\PIME\x64\PIMETextService.dll" (run as administrator)

-   Remove `C:\Program Files (X86)\PIME`

-   NOTICE: the `regsvr32` command needs to be run as Administrator. Otherwise you'll get access denied error.

# Bug Report

Please report any issue to [here](https://github.com/EasyIME/PIME/issues).
