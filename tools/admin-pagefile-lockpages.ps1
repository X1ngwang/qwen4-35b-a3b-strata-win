# 需要管理员权限：1) 在 D: 建 10 GB 页面文件  2) 给当前用户加「锁定内存页」权限
# 用法：右键 → 使用 PowerShell 运行，或 powershell -ExecutionPolicy Bypass -File admin-pagefile-lockpages.ps1
$ErrorActionPreference = "Continue"
$log = "E:\stratra\logs\admin-pagefile-lockpages.log"
function Say($m) { $line = "$(Get-Date -Format 'HH:mm:ss')  $m"; Write-Output $line; Add-Content -Path $log -Value $line }

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = (New-Object Security.Principal.WindowsPrincipal($me)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Say "run as $($me.Name), admin=$isAdmin"
if (-not $isAdmin) { Say "NOT ADMIN - nothing done"; exit 1 }

# ---- 1) 页面文件 D:\pagefile.sys 10 GB 固定 ----
$pf = "D:\pagefile.sys"
$have = Get-CimInstance Win32_PageFileSetting -ErrorAction SilentlyContinue | Where-Object { $_.Name -ieq $pf }
if ($have) {
    Say "page file already configured: $pf $($have.InitialSize)-$($have.MaximumSize) MB"
} else {
    try {
        New-CimInstance -ClassName Win32_PageFileSetting -Property @{ Name = $pf; InitialSize = [uint32]10240; MaximumSize = [uint32]10240 } | Out-Null
        Say "page file created: $pf 10240-10240 MB"
    } catch { Say "page file FAILED: $($_.Exception.Message)" }
}

# ---- 2) SeLockMemoryPrivilege ----
$sid = $me.User.Value
$inf = Join-Path $env:TEMP "strata-sec-rights.inf"
$db  = Join-Path $env:TEMP "strata-secedit.sdb"
& secedit /export /areas USER_RIGHTS /cfg $inf | Out-Null
if (-not (Test-Path $inf)) { Say "secedit export FAILED"; exit 1 }
$lines = [System.Collections.Generic.List[string]](Get-Content $inf)
$hit = -1
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^\s*SeLockMemoryPrivilege\s*=') { $hit = $i; break }
}
if ($hit -ge 0) {
    $val = ($lines[$hit] -split '=', 2)[1].Trim()
    if ($val -notmatch [regex]::Escape($sid)) { $lines[$hit] = "SeLockMemoryPrivilege = $val,*$sid" }
} else {
    $sec = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i].Trim() -eq '[Privilege Rights]') { $sec = $i; break } }
    if ($sec -lt 0) { Say "no [Privilege Rights] section - FAILED"; exit 1 }
    $lines.Insert($sec + 1, "SeLockMemoryPrivilege = *$sid")
}
Set-Content -Path $inf -Value $lines -Encoding Unicode
& secedit /configure /db $db /cfg $inf /areas USER_RIGHTS | Out-Null
$check = Select-String -Path $inf -Pattern 'SeLockMemoryPrivilege' | Select-Object -First 1
Say "rights line now: $($check.Line)"
Say "done. 页面文件和权限都要下次登录/重启才完全生效。"
