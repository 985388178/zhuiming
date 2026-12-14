# zhuiming · Windows 工具链

[![Windows toolchain probe](https://github.com/985388178/zhuiming/actions/workflows/pc-probe.yml/badge.svg)](https://github.com/985388178/zhuiming/actions/workflows/pc-probe.yml)

这是 Godot 4.7.2 / GDScript 的 Windows x64 工程起点。仓库当前只验证开发工具、自动测试和打包，不包含可玩的游戏。检测工程与将来的游戏代码相互独立。

## 获取自动构建

1. 进入 [GitHub Actions](https://github.com/985388178/zhuiming/actions/workflows/pc-probe.yml)，选择与目标提交对应的成功运行。
2. 在 **Artifacts** 下载 `toolchain-probe-windows-x64`，解压并保持 `probe.exe` 与 `probe.pck` 同目录。构建和日志保留 3 天。
3. 这是自动退出的空场景，不是游戏演示。在 PowerShell 中可运行以下命令检查启动标记：

```powershell
Start-Process .\probe.exe -ArgumentList '--headless --log-file probe.log' -Wait
Select-String -Path .\probe.log -Pattern 'PROBE_READY release'
```

## 在开发机器复现

在仓库根目录打开 PowerShell。本机启动脚本针对 Q 盘的 DSH 环境；首次安装需联网，随后检查可离线运行。

```powershell
.\pc.cmd setup   # 校验并安装便携工具、模板和检测证书
.\pc.cmd check   # 导入、正反测试、场景、数据包、Windows 导出及启动
.\pc.cmd remote  # 只读检查远端
.\pc.cmd comfy   # 可选：本机 ComfyUI 无模型检查，不在 CI 运行
.\pc.cmd editor  # 打开便携 Godot 项目管理器
```

详见[工具链说明](docs/toolchain.md)。[tools/probe](tools/probe/) 是独立检测工程，[game](game/) 预留给后续正式项目。工作流只上传检测产物，不发布到任何商店。
