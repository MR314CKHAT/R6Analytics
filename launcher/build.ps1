# Builds R6Analytics.exe (the double-click launcher) into the project root.
# Uses the C# compiler that ships with Windows (.NET Framework 4) - nothing is downloaded.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $csc)) { throw "csc.exe (.NET Framework 4) not found" }
$out = Join-Path $root "R6Analytics.exe"
& $csc /nologo /target:winexe /optimize+ /out:$out `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    (Join-Path $here "R6Analytics.cs")
if ($LASTEXITCODE -ne 0) { throw "build failed" }
Write-Output "built $out"
