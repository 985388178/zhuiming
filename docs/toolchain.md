# Windows 工具链说明

## 本机与 CI

本机从 Q 盘仓库根目录执行 [pc.cmd](../pc.cmd)，使用同级的 `pc-kit` 和 DSH 的 Python。请关闭编辑器后再运行 `setup`；首次下载约 1.4 GB，安装脚本按固定 SHA-256 校验官方压缩包，只提取 Windows x64 所需模板。已安装的目录按版本标记复用，不覆盖来源不明的已有工具。

[GitHub Actions](../.github/workflows/pc-probe.yml) 在 GitHub 托管的 Windows 临时环境执行相同的 Python 脚本，不需要本机服务或发布密钥：

```powershell
python -I -B tools/setup_pc.py --git
python -I -B tools/check_pc.py
```

推送或 PR 涉及 `tools/probe/**`、`tools/*_pc.py` 或本工作流时触发。也可从 Actions 页面选择 **Run workflow**。当前工作流只测试检测工程，正式游戏立项后需另加测试目标和触发路径。

## 判定标准

- [安装器](../tools/setup_pc.py) 固定 Godot 4.7.2、同版本导出模板和便携 MinGit。编辑器以自包含模式运行，检测工程使用 MinGit 自带的 CA 包，不关闭 TLS 校验。
- [测试入口](../tools/check_pc.py) 检查退出码和日志。故意错误的场景名应得到 `PROBE_TEST_FAIL` 和退出码 1；正常场景须得到 `PROBE_TEST_PASS` 和退出码 0。
- 分别验证主场景、单独导出的 PCK 和 Windows Release 程序。Release 进程必须输出 `PROBE_READY release`，且没有脚本、着色器或引擎报错。
- 本机输出位于 `build/windows`，日志位于 `build/checks`。CI 成功时上传 `toolchain-probe-windows-x64`，另存 `probe-logs` 便于排错。各保留 3 天。无头启动不验证显示效果、游戏玩法或性能。

## 可选美术服务

[ComfyUI 检查](../tools/check_comfy.py) 只访问本机服务。确认输出、临时和用户目录位于 Q 盘且队列空闲后，运行 `EmptyImage → PreviewImage`，回读并检查 64×32 PNG 的所有像素是否为 `#336699`。这项检查不加载模型，也不验证 AI 生成质量。

不要提交本机服务配置、凭据、模型权重、编辑器缓存或构建产物。
