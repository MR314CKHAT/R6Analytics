# Builds R6Analytics.exe (single-file, double-click launcher) into the project root.
#   1. launcher/make_payload.py packs the local Python 3.14 runtime + src/ + config/
#      (git-tracked files only) into launcher/build/payload.zip,
#   2. the C# compiler that ships with Windows (.NET Framework 4) builds the exe and
#      embeds payload.zip as a resource.
# Nothing is downloaded.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "py"; $pyArgs = @("-3.14") } else { $pyArgs = @() }
& $python @pyArgs -I (Join-Path $here "make_payload.py")
if ($LASTEXITCODE -ne 0) { throw "payload build failed" }

$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $csc)) { throw "csc.exe (.NET Framework 4) not found" }
$payload = Join-Path $here "build\payload.zip"
$out = Join-Path $root "R6Analytics.exe"
& $csc /nologo /target:winexe /optimize+ /out:$out `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll `
    "/resource:$payload,payload.zip" `
    (Join-Path $here "R6Analytics.cs")
if ($LASTEXITCODE -ne 0) { throw "build failed" }
Write-Output ("built {0} ({1:N1} MB)" -f $out, ((Get-Item $out).Length / 1MB))
