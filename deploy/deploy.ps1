# Botni serverga qo'yadi.
#   Birinchi marta (baza, .env, to'lov sessiyasi bilan):
#     powershell -ExecutionPolicy Bypass -File deploy\deploy.ps1 -Server 1.2.3.4 -Key C:\yo'l\kalit.pem -Migrate
#   Keyin faqat kodni yangilash: shu buyruq, -Migrate siz
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$User = "ubuntu",
    [switch]$Migrate
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$Key = (Resolve-Path $Key).Path
$target = "$User@$Server"
$opts = @("-i", $Key, "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=accept-new")
$session = Join-Path $env:LOCALAPPDATA "uzum-slot-bot\pay.session"

function Assert-Ok([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What (kod $LASTEXITCODE)" } }

# ssh boshqalar o'qiy oladigan kalitni qabul qilmaydi
icacls $Key /inheritance:r /grant:r "${env:USERNAME}:R" | Out-Null

# Uzum bu serverdan ochiladimi: tokensiz so'rovga 401 kutiladi
$code = ssh @opts $target "curl -s -m 20 -o /dev/null -w '%{http_code}' https://api-seller.uzum.uz/api/seller/shop/ || true"
if ($code -ne "401") { throw "Uzum API serverdan ochilmadi (javob: '$code'). Hech narsa ko'chirilmadi." }
Write-Host "Uzum API ochiladi"

if ($Migrate) {
    # Ikki nusxa bir vaqtda ishlasa: Telegram to'lov sessiyasini bekor qiladi, bitta vaqt ikki marta band qilinishi mumkin
    $local = @(Get-CimInstance Win32_Process -Filter "Name like 'py%'" | Where-Object { $_.CommandLine -match 'bot\.py|payment_login\.py' })
    if ($local.Count) { throw "Bot shu kompyuterda ishlayapti (PID $($local.ProcessId -join ', ')). Avval to'xtating." }
    ssh @opts $target "test ! -e /opt/uzum-slot-bot/.env"
    Assert-Ok "Serverda bot allaqachon bor, -Migrate siz ishga tushiring"
}

$tmp = Join-Path $env:TEMP ("uzum-deploy-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory "$tmp\deploy" | Out-Null
try {
    Copy-Item "$root\*.py", "$root\requirements.txt" $tmp
    Copy-Item "$root\deploy\setup.sh", "$root\deploy\backup.sh", "$root\deploy\uzum-slot-bot.service" "$tmp\deploy"
    if ($Migrate) {
        New-Item -ItemType Directory "$tmp\private" | Out-Null
        Copy-Item "$root\.env" "$tmp\private\.env"
        if (Test-Path $session) { Copy-Item $session "$tmp\private\pay.session" }
        & "$root\.venv\Scripts\python.exe" -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" "$root\data.db" "$tmp\private\data.db"
        Assert-Ok "Baza nusxasi olinmadi"
    }
    ssh @opts $target "rm -rf ~/uzum-upload && mkdir -m 700 ~/uzum-upload"
    Assert-Ok "Serverga ulanib bo'lmadi"
    & "$env:SystemRoot\System32\tar.exe" -czf "$tmp.tgz" -C $tmp .
    Assert-Ok "Arxiv tuzilmadi"
    scp -q @opts "$tmp.tgz" "${target}:uzum-upload/upload.tgz"
    Assert-Ok "Fayllar yuborilmadi"
    ssh @opts $target "cd ~/uzum-upload && tar -xzf upload.tgz && rm upload.tgz && cd ~; sed -i 's/\r$//' ~/uzum-upload/deploy/*; `$(command -v sudo || true) bash ~/uzum-upload/deploy/setup.sh; rc=`$?; rm -rf ~/uzum-upload; exit `$rc"
    Assert-Ok "O'rnatish xato bilan tugadi"
}
finally {
    Remove-Item -Recurse -Force $tmp
    if (Test-Path "$tmp.tgz") { Remove-Item -Force "$tmp.tgz" }
}

if ($Migrate -and (Test-Path $session)) {
    # Bu yerda tasodifan ishga tushsa, serverdagi sessiyani buzmasin
    Rename-Item $session "pay.session.moved"
}
Write-Host "Tayyor. Log: ssh -i `"$Key`" $target `"sudo journalctl -u uzum-slot-bot -f`""
