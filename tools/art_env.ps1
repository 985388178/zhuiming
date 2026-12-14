# Run in a short-lived PowerShell process. Keep the cloud PC's existing launcher authoritative.
$cliArgs = @($args)
$paths = 'Q:\AI\paths.ps1'
if (-not (Test-Path -LiteralPath $paths -PathType Leaf)) { throw "Restore $paths first." }
. $paths
$ErrorActionPreference = 'Stop'
if (-not $COMFY_PY -or -not (Test-Path -LiteralPath $COMFY_PY -PathType Leaf)) {
    throw 'Preinstalled ComfyUI Python not found. Mount the cloud AI disk first.'
}
if ($SERVER -ne 'http://127.0.0.1:8188') { throw 'Expected the existing image service on 8188.' }
foreach ($dir in @($CACHE,$COMFY_IN,$COMFY_OUT,$COMFY_TMP,$COMFY_USER,$Q_MODELS,$EXTRA_YAML,$LOGS,$PSScriptRoot)) {
    if ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($dir)) -ne 'Q:\') { throw "Expected Q: $dir" }
}
Set-ProjectEnv
$env:PYTHONHOME = ''
$env:PYTHONPATH = ''
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:TORCH_HOME = Join-Path $CACHE 'torch'
$env:CUDA_CACHE_PATH = Join-Path $CACHE 'cuda'
$env:COMFY_OUT_Q = $COMFY_OUT
$env:COMFY_TEMP_Q = $COMFY_TMP
$env:COMFY_USER_Q = $COMFY_USER
$env:COMFY_EXTRA_Q = $EXTRA_YAML
$env:COMFY_MODELS_Q = $Q_MODELS
& $COMFY_PY -I -B -u (Join-Path $PSScriptRoot 'art.py') @cliArgs
exit $LASTEXITCODE
