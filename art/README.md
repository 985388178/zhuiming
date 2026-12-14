# 美术流水线：Z 盘预装，Q 盘持久化

## 自动化测试

[Art pipeline checks](../.github/workflows/art-tests.yml) 在美术脚本、工作流、配方、依赖或检测工程相关的 push 和 PR 上运行，也可[手动触发](https://github.com/985388178/zhuiming/actions/workflows/art-tests.yml)。执行器为 GitHub 托管的 Windows x64，使用 CPython 3.11。它不会调用云电脑的 ComfyUI、读取本机模型或发布任何游戏素材。

在仓库根目录执行以下命令。第一条安装命令仅用于干净的 Windows x64 Python 3.11 测试环境，**不要在预装 ComfyUI 环境中升级或重装依赖**。已有 NumPy 和 Pillow 时直接从第二条开始。测试夹具保存在仓库 `build/art-tests` 的临时子目录，测试结束后清理。

```powershell
python -m pip install --only-binary=:all: --require-hashes -r tools/requirements-art-ci.txt
python -I -B -m unittest discover -s tools -p 'test_art*.py' -v
```

- [图像处理](../tools/test_art_matte.py)：验证透明度、裁剪、留白、去白边、已透明输入、多个主体、模拟 ONNX 遮罩与异常预测。
- [生产批次](../tools/test_art_batch.py)：使用公开配方、虚构底模和合成图片，验证提示词注入、缓存命中与失效、坏图拦截、失败时保留上批结果、审批状态和篡改检测。
- [共享服务](../tools/test_art_runtime.py)：模拟端口占用、超时、队列忙、任务失败、错误服务和预览下载。不会真的启动或重启服务。

在本机 Q 盘或 GitHub 托管 Windows 执行器上，还可执行下面的 Godot 集成测试。已安装便携编辑器及 MinGit 可跳过第一条。安装只需编辑器和 CA 证书，无须下载导出模板。故意把 64×64 图当作 32×32 导入必须得到明确的尺寸错误，随后按正确尺寸导入并核验每个像素的 Alpha。该步骤不是 AI 模型质量测试。

```powershell
python -I -B tools/setup_pc.py --git --editor-only
python -I -B tools/check_art_import.py
```

## 从公开仓库恢复生产环境

运行测试不需要以下配置。**实际生成**则要求本机已有 Q 盘启动器、Z 盘预装 ComfyUI、Godot、MinGit、`create-game-assets` 质检脚本、底模和抠图权重。仓库不安装或备份这些本机依赖。

1. 先恢复本地备份。仅在配置缺失时，将 [runtime.example.json](runtime.example.json) 复制到仓库同级 `pc-kit/art/runtime.json`，不要覆盖现有索引。填入 `Q:/AI/ComfyUI/models/checkpoints/` 下自己的 SDXL 模型路径和实际小写 SHA-256；旧配置的 `legacy_cache_id` 是可选的兼容字段，恢复旧批次时请保留。
2. 将已获许可的 [U²-Net 小模型](https://github.com/danielgatis/rembg/releases/tag/v0.0.0) `u2netp.onnx` 放在该索引旁，核对其哈希与样例一致。用 `(Get-FileHash -Algorithm SHA256 '实际文件路径').Hash.ToLowerInvariant()` 核对。校验失败先确认下载来源与版本，不要直接改成未知文件的哈希。
3. [工作流模板](icon-api.json) 是 ComfyUI API 图，不是网页拖放的画布文件。运行时填入模型名、正负提示和种子。样张的裁切参数只匹配原始缓存，换模型后先审单件并按新图调整，见[风格规范](STYLE.md)。

## 云电脑重启后

在 Z 盘预装工具和 Q 盘数据挂载完成后双击 [art.cmd](../art.cmd)，或在仓库根目录执行 `./art.cmd verify sample`。双击窗口显示 `SHARED COMFY READY` 即表示通过。**不需要重装软件，也不用另开一个 ComfyUI。**

1. [入口](../tools/art_env.ps1) 直接调用本机已有 `Q:\AI\paths.ps1` 的路径探测与 `Set-ProjectEnv`，恢复 Q 盘的输入、输出、缓存、临时和用户目录。使用探测到的预装 Python，忽略残留的 Python 路径变量，不写入预装目录。
2. 连接 `http://127.0.0.1:8188`。已有服务可用时直接复用。仅当明确拒绝连接且端口可绑定时，才调用原 `Q:\AI\start_project.ps1`，由它生成模型配置并启动。不要同时手动启动两个入口。服务运行后保留，不由游戏脚本停机、清队列或卸载模型。游戏入口不调用全机恢复脚本，也不操作 8190 视频工作台。
3. 核对实际程序入口、Q 盘各目录和模型、CUDA，自检用 64×32 无模型工作流，再复核已有完整样张的哈希、尺寸和 Godot 导入后每个像素的 Alpha。自检不会重新生成 AI 图片。若首次使用且没有历史结果，先用 `doctor`，再用 `make`。

## 命令

```powershell
.\art.cmd doctor                   # 检查共享服务、运行库和模型，不要求服务运行在 CUDA 模式
.\art.cmd verify sample            # 重启后复核，双击的默认操作
.\art.cmd make herbs --only leaf   # 先看单件，已存在时使用缓存
.\art.cmd make sample              # 补齐缺少的原图，再处理整个批次
.\art.cmd finish sample            # 只处理已有原图，不访问服务
.\art.cmd audit sample             # 检查最新完整结果，不访问服务
```

`finish`、`audit` 和缓存命中仍使用预装 Python，不需要 ComfyUI 在线。`pc.cmd comfy` 是旧的纯接口检测，不会启动服务。需要视频工作台时照常使用你自己的入口，不是游戏美术的前置步骤。

## 新建批次

- 复制 [叶片配方](batches/herbs.json) 或 [药水配方](batches/sample.json)，改批次文件名、每项的 `id`、`subject` 和 `seed`，删除样张专用的 `floor_for`、`floor_y`、`crop_for`、`crop`。先运行 `./art.cmd make 批次名 --only 道具ID`，看明暗底预览，再处理全批。文件名和 ID 用小写字母开头，其余为小写字母、数字、短横线或下划线，最多 48 字符。单批 1–32 件，支持 32/64/128/256/512 方图。
- `paper` 适用于浅底单主体；`u2netp` 使用 Q 盘小模型做 CPU 分割，适合阴影和复杂边缘。分割失败不发布为最新批次；看 `rejected.json` 和原图后再决定如何处理。
- 对外框或附带文字，设置 `crop_for` 为原图目录编号，`crop` 为 `[左,上,右,下]`，从 0 起算，右下不含。对镜面倒影，设置 `floor_for` 和 `floor_y`，只用于 `u2netp`。两种裁切互斥；编号不符不沿用旧参数。调整抠图或尺寸用 `finish`，不需要再次采样。
- 缓存按模型哈希和工作流参数定位，旧批次保持旧编号。预装版本更新后仍复用既有结果；要验证实际推理请改种子，观察 `SAMPLING` 和来源记录的真实服务版本，而不是 `CACHE_HIT`。共享队列忙时不会提交；已提交后网络出错，先按 `attempt.json` 的任务 ID 查 8188 历史，避免重复生成。

## Q 盘需要保留的内容

| 位置 | 用途 |
|---|---|
| `Q:\AI` | 已有的 `paths.ps1`、`start_project.ps1`、`ComfyUI\models\checkpoints`、扩展、工作流和用户目录；预装工具启动时刷新 `extra_model_paths.yaml` |
| 仓库同级 `pc-kit/art` | 仅 `runtime.json`（底模路径与指纹、旧缓存兼容标记）和 `u2netp.onnx`，合计约 4.4 MiB；不再包含 Python、PyTorch、ComfyUI 或前端 |
| 仓库 `art/local` | `sources` 原图、实际工作流、种子、任务记录；每批 `latest.json` 指向最近成功结果。含透明图、蒙版、预览、来源、许可及 Godot 记录。此目录不进公开 Git |
| 项目、`pc-kit` 中的 Godot 和 Git、Q 盘 DSH 的 `create-game-assets` | 脚本、配方、质检和导入。只重建 `build/art-import` 检测工程，不动正式游戏 |

如服务入口或写入目录不符、端口异常、模型哈希变化，请检查原有配置和 `Q:\AI\logs`，不要强行覆盖。Z 盘初始化只要仍提供兼容的 Python（当前 3.11）、ComfyUI、Pillow、NumPy、ONNX Runtime、CUDA 即可；若预装软件被移除或升级不兼容，需要重新适配。没有跨盘复制或开机安装程序。仅克隆 Git 不能恢复忽略的素材与本机依赖，请另外备份 Q 盘。所有样张为技术候选，未经美术和许可审核不应发布。
