# fix-jarvis-sync.ps1 -- corrige les DENY appliques a tort par les scripts precedents.
#
# Cause : le drapeau W en icacls (simple right) correspond a FILE_GENERIC_WRITE qui INCLUT
# SYNCHRONIZE. En denysing W, on prive jarvis de SYNCHRONIZE, sans quoi il ne peut plus
# ouvrir de handle en lecture (Get-ChildItem, EnumerateFileSystemEntries, cd) meme si
# une regle Allow RX ou Users:RX est en place.
#
# Fix : retirer tous les DENY existants pour jarvis, puis re-appliquer un DENY constitue
# uniquement de bits specifiques d'ecriture/suppression (WD,AD,WA,WEA,DE,DC), SANS S.
#
# ⚠️ Windows PowerShell 5.1, administrateur.

param(
    [string]$Username = 'jarvis',
    # Cibles ou le deny (W,...) est actif et fait mal : setup-jarvis-user + fix-jarvis-leaks groupe 2.
    [string[]]$Targets = @(
        'C:\Users\Sam\Documents\A lire',
        'C:\ProgramData',
        'C:\AMD',
        'C:\Ark',
        'C:\Autodesk',
        'C:\Riot Games',
        'C:\WCH.CN',
        'C:\Users\Public'
    )
)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Desktop') { throw "Windows PowerShell 5.1 requis." }
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "Admin requis." }

# WD = Write Data ; AD = Append Data ; WA = Write Attributes ; WEA = Write Extended Attributes ;
# DE = Delete ; DC = Delete Child. Pas de S (Synchronize), pas de W simple.
$writeFlags = '(OI)(CI)(WD,AD,WA,WEA,DE,DC)'

foreach ($p in $Targets) {
    if (-not (Test-Path -LiteralPath $p)) { Write-Host "SKIP absent : $p" -ForegroundColor DarkGray; continue }
    Write-Host "== $p ==" -ForegroundColor Cyan

    Write-Host "  1. suppression des DENY existants pour $Username"
    & icacls $p /remove:d $Username | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls /remove:d a echoue sur $p (code $LASTEXITCODE)" }

    Write-Host "  2. re-application du DENY correct (sans SYNCHRONIZE)"
    & icacls $p /deny "${Username}:$writeFlags" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls /deny a echoue sur $p (code $LASTEXITCODE)" }

    Write-Host "  3. verification ACL jarvis :"
    (& icacls $p) | Select-String -Pattern $Username | ForEach-Object { Write-Host "     $_" }
}

Write-Host ""
Write-Host "Verification jarvis_authorized_keys (doit rester intact) :" -ForegroundColor Cyan
$authFile = 'C:\ProgramData\ssh\jarvis_authorized_keys'
if (Test-Path -LiteralPath $authFile) {
    $bad = (Get-Acl $authFile).Access | Where-Object { $_.IdentityReference -like "*$Username*" }
    if ($bad) { Write-Warning "  entree pour $Username presente sur $authFile" }
    else { Write-Host "  OK : aucune entree pour $Username." -ForegroundColor Green }
}

Write-Host ""
Write-Host "Termine. Relance l'audit depuis CT 109." -ForegroundColor Green
