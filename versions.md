# Windows 版本支持说明

## 结论

当前版本的哈利路亚英文输入法（Hallelujah-Windows）**实际支持 Windows 8.1 / 10 / 11**（在 64 位系统上同时支持 32 位与 64 位应用输入），**不支持 Windows 7**。

在 **Windows 7** 上，安装包不会拦截安装，但安装后输入法无法正常工作，原因是捆绑的 Python 后端运行时（CPython 3.11.1）本身不支持 Windows 7。

## 各层级的系统版本依据

仓库中不同层的最低系统要求并不一致：C++ 框架层保留了 Vista/Win7 兼容分支，而嵌入的 Python 运行时要求更高的系统版本。

| 层面 | 最低系统要求 | 代码/配置证据 |
| --- | --- | --- |
| NSIS 安装器门槛 | 只检查 `AtLeastWinVista`（Vista 及以上）；低于 Vista 弹窗退出，注释说明 Windows XP 的 TSF 不完整 | `installer/installer.nsi:254-258` |
| C++ 输入法模块（PIMETextService / PIMELauncher） | 编译宏 `_WIN32_WINNT=0x0600`（Vista）；运行时通过 `IsWindowsVistaOrGreater()` 和 `IsWindows8OrGreater()` 区分 Win7 时代与 Win8 之后的语言栏/TSF 行为 | `CMakeLists.txt:32`、`PIMELauncher/PipeSecurity.cpp:144`、`PIMETextService/DllEntry.cpp:82`、`PIMETextService/PIMEClient.cpp:617` |
| VC++ 运行库 | 安装器检测 `ucrtbase.dll` / `msvcp140.dll`，缺失时下载并安装 VS2022 VC++ Redist（失败时引导 KB2999226 UCRT 更新） | `installer/installer.nsi:291` 起 `ensureVCRedist` |
| 捆绑的 Python 后端（决定性限制） | **CPython 3.11.1**。CPython 自 3.9 起放弃 Windows 7 支持，官方最低要求为 **Windows 8.1**（Windows 8.0 也不在官方支持范围内） | `python/python3/virtualenv/pyvenv.cfg`（`version_info = 3.11.1.final.0`）、`python/python3/virtualenv/Lib/site-packages/orjson-3.10.9.dist-info/WHEEL`（`cp311` wheel） |

补充说明：

- **架构位数**：安装器同时打包并注册 `PIMETextService_x86.dll` 和 `PIMETextService_x64.dll`（`installer/installer.nsi:264-265`），因此在 64 位 Windows 上可同时为 32 位和 64 位应用程序提供输入。
- **CI 构建机不代表最低支持系统**：GitHub Actions 的 `windows-latest` 和 AppVeyor 的 `Visual Studio 2019` 只是编译与测试环境镜像版本，不等于终端用户的最低可用 Windows 版本。
- **README 中的路径示例**：README 提到了 Windows 11 下的日志路径和 Windows 8 相关的语言栏说明，但未单独列出正式的用户系统支持矩阵；本文档用于补充这一说明。

## Windows 7 上的实际表现

1. 安装器检查到系统版本 ≥ Vista（6.0），顺利通过 `.onInit` 版本检查并完成文件释放与输入法注册。
2. 用户切换到该输入法后，`PIMELauncher.exe` 尝试启动后端进程 `python\python3\virtualenv\Scripts\python.exe server.py`（见 `backends.json` 的 `python` 配置）。
3. CPython 3.11 依赖 Windows 8/8.1 之后的系统接口且显式放弃 Win7 支持，进程无法正常启动；守护进程反复尝试拉起后端失败。
4. 外在现象通常是：安装看似成功、语言栏里能看到输入法，但敲字母没有候选窗、无法上屏英文。

## Windows 8.0 的情况

同理，Windows 8.0（非 8.1）虽然高于 Vista/Win7，C++ 层也会走 `IsWindows8OrGreater()` 分支，但捆绑的 CPython 3.11 官方最低要求为 Windows 8.1，因此 Windows 8.0 也不在实际支持范围内。

## 若一定要支持 Windows 7（不推荐）

理论上需要把整套嵌入 Python 降级到 **Python 3.8.10**（最后一个官方支持 Windows 7 的 CPython 版本），并配套处理：

- 将依赖包替换为支持 `cp38` / Win7 的版本（如降级 `orjson`，确认 `loguru`、`autocorrect`、`pyphonetics`、`textdistance` 等在 Python 3.8 下可用）；
- 同步调整 `python/python3/` 嵌入式运行时、`pyvenv.cfg` 与虚拟环境结构，并在 Win7 SP1 + UCRT（KB2999226）环境下重新构建和注册测试 x86/x64 模块；
- 在真实 Win7 机器上验证经典语言栏 TSF 路径（非 Win8 systray mode icon 路径）。

当前重构后的 Python 层代码语法本身兼容 Python 3.8，但工具链整体降级成本高，且 Windows 7 已结束官方支持多年，建议仅在确有硬需求时作为独立维护分支考虑，日常使用请选择 Windows 10 或 Windows 11。
