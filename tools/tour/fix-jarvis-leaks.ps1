# fix-jarvis-leaks.ps1 — colmate les dossiers à la racine de C:\ ou jarvis
# pouvait ecrire (heritage d'ACL par defaut sur des dossiers crees par l'utilisateur).
#
# ⚠️ Windows PowerShell 5.1, en administrateur.
#
# Deux niveaux de refus, tous heritables (OI)(CI) :
#   - GROUPE 1 (LECTURE + ECRITURE refusees, F = full deny) : dossiers persos, jarvis n'a rien a y lire.
#   - GROUPE 2 (ECRITURE seule refusee) : dossiers systeme ou d'applications, lecture laissee pour ne
#     pas casser d'eventuels programmes lances par jarvis.
#
# C:\jarvis-sandbox : NON traite. Son grant explicite (Modify) prime sur un deny herite -- il reste RW.
# C:\ProgramData\ssh\jarvis_authorized_keys : NON affecte. Son ACL a ete recopiee avec /inheritance:r
# dans setup-jarvis-user.ps1, donc l'heritage depuis C:\ProgramData ne descend pas jusqu'a lui.
# On le verifie explicitement en fin de script.

param(
    [string]$Username = "jarvis",

    # LECTURE + ECRITURE refusees
    [string[]]$DenyAll = @(
        'C:\workspace',
        'C:\workspaces',
        'C:\.cache'
    ),

    # ECRITURE seule refusee (lecture laissee)
    [string[]]$DenyWrite = @(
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

if ($PSVersionTable.PSEdition -ne 'Desktop') {
    throw "Windows PowerShell 5.1 requis (trouve PSEdition=$($PSVersionTable.PSEdition))."
}
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Exiger administrateur."
}

# Bits specifiques (WD,AD,WA,WEA,DE,DC) -- PAS le shortcut W qui inclut SYNCHRONIZE et casserait la lecture.
$writeFlags = '(OI)(CI)(WD,AD,WA,WEA,DE,DC)'

Write-Host "== Groupe 1 : refus TOTAL (F) pour $Username ==" -ForegroundColor Cyan
foreach ($p in $DenyAll) {
    if (-not (Test-Path -LiteralPath $p)) {
        Write-Host "  SKIP (absent) : $p" -ForegroundColor DarkGray
        continue
    }
    Write-Host "  DENY F : $p"
    & icacls $p /deny "${Username}:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls a echoue sur $p (code $LASTEXITCODE)" }
}

Write-Host ""
Write-Host "== Groupe 2 : refus ECRITURE pour $Username (lecture laissee) ==" -ForegroundColor Cyan
foreach ($p in $DenyWrite) {
    if (-not (Test-Path -LiteralPath $p)) {
        Write-Host "  SKIP (absent) : $p" -ForegroundColor DarkGray
        continue
    }
    Write-Host "  DENY W  : $p"
    & icacls $p /deny "${Username}:$writeFlags" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls a echoue sur $p (code $LASTEXITCODE)" }
}

Write-Host ""
Write-Host "== Verification jarvis_authorized_keys (doit rester SYSTEM + Administrateurs) ==" -ForegroundColor Cyan
$authFile = 'C:\ProgramData\ssh\jarvis_authorized_keys'
if (Test-Path -LiteralPath $authFile) {
    $acl = Get-Acl $authFile
    Write-Host "  Owner: $($acl.Owner)"
    Write-Host "  ACL :"
    $acl.Access | ForEach-Object { Write-Host ("    {0,-45} {1,-10} {2}" -f $_.IdentityReference, $_.AccessControlType, $_.FileSystemRights) }
    $bad = $acl.Access | Where-Object { $_.IdentityReference -like "*$Username*" }
    if ($bad) {
        Write-Warning "  ATTENTION : entree ACL pour $Username presente sur $authFile"
    } else {
        Write-Host "  OK : aucune entree pour $Username sur ce fichier." -ForegroundColor Green
    }
} else {
    Write-Warning "  $authFile introuvable."
}

Write-Host ""
Write-Host "Termine. Relance l'audit depuis CT 109 pour confirmer." -ForegroundColor Green
