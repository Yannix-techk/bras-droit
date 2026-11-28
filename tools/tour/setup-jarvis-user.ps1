# setup-jarvis-user.ps1 — configure la tour pour l'accès SSH restreint de JARVIS (CT 109).
#
# ⚠️ Doit être exécuté dans "Windows PowerShell" (5.1), PAS dans "PowerShell 7 (pwsh)".
#    Ouvre "Windows PowerShell" -> clic droit -> Exécuter en tant qu'administrateur.
#
# Exécution unique, mais idempotent (peut être relancé sans casser un état existant).
#
# Ce script :
#   1. installe et démarre OpenSSH Server (Windows) ;
#   2. crée un utilisateur local "jarvis" (mot de passe long aléatoire, jamais utilisé -- login par clé) ;
#   3. autorise UNE clé publique via un bloc "Match User" dans sshd_config, avec
#      les clés autorisées dans C:\ProgramData\ssh\jarvis_authorized_keys (propriété
#      Administrateurs, accès SYSTEM + Administrateurs uniquement) -- pas de profil
#      Windows créé, donc pas de piège jarvis.PC-TOUR ;
#   4. sshd_config est sauvegardé avant modification et vérifié avec `sshd -t` avant
#      redémarrage du service ; un bloc marqué "# BEGIN jarvis / # END jarvis"
#      permet une réécriture propre en cas de relance ;
#   5. n'ouvre le port 22 que depuis 192.168.50.20 (règle pare-feu dédiée,
#      la règle OpenSSH par défaut ouverte à tous est désactivée) ;
#   6. donne à jarvis un accès LECTURE SEULE sur "C:\Users\Sam\Documents\A lire"
#      (RX + refus explicite d'écriture) ;
#   7. crée C:\jarvis-sandbox et donne à jarvis un accès LECTURE + ÉCRITURE dessus.

param(
    [string]$Username         = "jarvis",
    [string]$AllowedIP        = "192.168.50.20",
    [string]$ReadOnlyPath     = "C:\Users\Sam\Documents\A lire",
    [string]$SandboxPath      = "C:\jarvis-sandbox",
    [string]$AuthorizedKey    = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDUIX759Dmw9jfKVUmZdxaaV+2/apgr71SJsCUghdp1Q agent@bras-droit -> tour jarvis"
)

$ErrorActionPreference = "Stop"

function Require-WindowsPowerShell5 {
    if ($PSVersionTable.PSEdition -ne 'Desktop') {
        throw "Ce script exige Windows PowerShell 5.1 (edition 'Desktop'). Tu tournes sur PSEdition=$($PSVersionTable.PSEdition), version $($PSVersionTable.PSVersion). Ouvre 'Windows PowerShell' (pas 'PowerShell 7'), en admin."
    }
    if ($PSVersionTable.PSVersion.Major -lt 5) {
        throw "Windows PowerShell 5.1 minimum requis (trouvé $($PSVersionTable.PSVersion))."
    }
    Write-Host "PowerShell : $($PSVersionTable.PSEdition) $($PSVersionTable.PSVersion)" -ForegroundColor DarkGray
}

function Require-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p  = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Ce script doit être exécuté depuis une console 'Exécuter en tant qu'administrateur'."
    }
}

function Ensure-OpenSSH {
    Write-Host "[1/7] OpenSSH Server..." -ForegroundColor Cyan
    $cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' | Select-Object -First 1
    if ($cap.State -ne 'Installed') {
        Add-WindowsCapability -Online -Name $cap.Name | Out-Null
    }
    Set-Service -Name sshd -StartupType Automatic
    Start-Service -Name sshd
    if (Get-Service -Name ssh-agent -ErrorAction SilentlyContinue) {
        Set-Service -Name ssh-agent -StartupType Manual
    }
    # Le premier démarrage de sshd crée C:\ProgramData\ssh et les clés hôte.
    if (-not (Test-Path 'C:\ProgramData\ssh')) {
        throw "C:\ProgramData\ssh introuvable après démarrage de sshd."
    }
    Write-Host "     sshd actif."
}

function Ensure-User {
    param([string]$Name)
    Write-Host "[2/7] Utilisateur local '$Name'..." -ForegroundColor Cyan
    $existing = Get-LocalUser -Name $Name -ErrorAction SilentlyContinue
    if (-not $existing) {
        Add-Type -AssemblyName System.Web
        $pwd = [System.Web.Security.Membership]::GeneratePassword(48, 12)
        $sec = ConvertTo-SecureString -String $pwd -AsPlainText -Force
        # New-LocalUser -Description est limité à 48 caractères.
        New-LocalUser -Name $Name -Password $sec -FullName "Jarvis (bras-droit)" `
            -Description "Compte SSH restreint pour JARVIS (CT 109)" `
            -PasswordNeverExpires -UserMayNotChangePassword | Out-Null
        Remove-Variable pwd, sec
        Write-Host "     Utilisateur créé (mot de passe aléatoire non conservé)."
    } else {
        Write-Host "     Existe déjà."
    }
    # jarvis reste dans "Users" par défaut (nécessaire pour ouvrir une session SSH).
    # Ne PAS l'ajouter à "Administrators" ni à "Remote Desktop Users".
}

function Set-JarvisAuthorizedKeys {
    param([string]$Name, [string]$Key)
    Write-Host "[3/7] Clés autorisées dans C:\ProgramData\ssh\jarvis_authorized_keys..." -ForegroundColor Cyan
    $file = 'C:\ProgramData\ssh\jarvis_authorized_keys'
    # Écrire le fichier (une seule clé) en ASCII sans BOM.
    [IO.File]::WriteAllText($file, ($Key.TrimEnd() + "`n"), (New-Object Text.ASCIIEncoding))
    # ACL : propriétaire = Administrateurs, ACL = SYSTEM + Administrateurs Full seulement.
    # C'est ce que sshd Windows exige pour un fichier d'authorized_keys hors du home
    # de l'utilisateur (voir doc OpenSSH Windows : le fichier ne doit être modifiable
    # que par SYSTEM et le groupe Administrateurs).
    icacls $file /inheritance:r | Out-Null
    # SIDs plutôt que noms localisés : *S-1-5-18 = SYSTEM, *S-1-5-32-544 = Administrateurs.
    icacls $file /grant '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
    $acl = Get-Acl $file
    $adminSid = New-Object Security.Principal.SecurityIdentifier("S-1-5-32-544")
    $acl.SetOwner($adminSid)
    Set-Acl -Path $file -AclObject $acl
    Write-Host "     Fichier écrit, ACL SYSTEM + Administrateurs uniquement."
}

function Update-SshdConfig {
    param([string]$Name)
    Write-Host "[4/7] sshd_config : bloc Match User $Name..." -ForegroundColor Cyan
    $cfg = 'C:\ProgramData\ssh\sshd_config'
    if (-not (Test-Path $cfg)) {
        throw "$cfg introuvable."
    }
    # Sauvegarde datée (une par exécution) -- jamais écrasée.
    $bak = "$cfg.bak.$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    Copy-Item -Path $cfg -Destination $bak
    Write-Host "     Sauvegarde : $bak"

    $begin = '# BEGIN jarvis'
    $end   = '# END jarvis'
    $block = @"
$begin
Match User $Name
    AuthorizedKeysFile __PROGRAMDATA__/ssh/jarvis_authorized_keys
    PasswordAuthentication no
    AllowTcpForwarding no
    PermitTTY yes
$end
"@
    # Retirer un bloc jarvis existant, puis ajouter le nouveau.
    $lines = Get-Content $cfg
    $out = New-Object System.Collections.Generic.List[string]
    $inside = $false
    foreach ($l in $lines) {
        if ($l -match [regex]::Escape($begin)) { $inside = $true; continue }
        if ($l -match [regex]::Escape($end))   { $inside = $false; continue }
        if (-not $inside) { $out.Add($l) }
    }
    # Nettoyer les blank lines en fin.
    while ($out.Count -gt 0 -and [string]::IsNullOrWhiteSpace($out[$out.Count - 1])) {
        $out.RemoveAt($out.Count - 1)
    }
    $out.Add('')
    $out.Add($block)
    # Écrire en ASCII sans BOM (sshd n'aime pas le BOM UTF-8 sur Windows).
    [IO.File]::WriteAllLines($cfg, $out.ToArray(), (New-Object Text.ASCIIEncoding))

    # Test de la config avant redémarrage.
    Write-Host "     Test 'sshd -t'..."
    $test = & 'C:\Windows\System32\OpenSSH\sshd.exe' -t -f $cfg 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "sshd -t a échoué :"
        $test | ForEach-Object { Write-Warning "     $_" }
        Write-Warning "Restauration de $bak..."
        Copy-Item -Path $bak -Destination $cfg -Force
        throw "sshd_config invalide, restauré depuis $bak."
    }
    Write-Host "     Config valide, redémarrage de sshd..."
    Restart-Service -Name sshd
    Write-Host "     sshd redémarré."
}

function Set-FirewallRule {
    param([string]$IP)
    Write-Host "[5/7] Pare-feu : port 22 depuis $IP uniquement..." -ForegroundColor Cyan
    $ruleName = "OpenSSH-Server-In-TCP-jarvis"
    # La règle par défaut a un DisplayName localisé mais son Name interne est stable :
    Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction SilentlyContinue | ForEach-Object {
        Set-NetFirewallRule -Name $_.Name -Enabled False
        Write-Host "     Règle par défaut '$($_.Name)' ($($_.DisplayName)) désactivée."
    }
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
    New-NetFirewallRule -DisplayName $ruleName `
        -Direction Inbound `
        -Protocol TCP `
        -LocalPort 22 `
        -RemoteAddress $IP `
        -Action Allow `
        -Profile Any `
        -Description "SSH entrant reserve a l'assistant Jarvis (CT 109)" | Out-Null
    Write-Host "     Regle creee : TCP 22 depuis $IP seulement."
}

function Set-PathReadOnly {
    param([string]$Name, [string]$Path)
    Write-Host "[6/7] $Path -> $Name en lecture seule..." -ForegroundColor Cyan
    if (-not (Test-Path $Path)) {
        Write-Warning "     $Path n'existe pas encore ; règle non appliquée. Crée le dossier puis relance."
        return
    }
    icacls $Path /grant:r "${Name}:(OI)(CI)RX" | Out-Null
    # Bits specifiques uniquement (pas de W simple, qui inclut SYNCHRONIZE et casserait la lecture) :
    # WD = Write Data, AD = Append Data, WA/WEA = Write Attributes / Extended, DE = Delete, DC = Delete Child.
    icacls $Path /deny "${Name}:(OI)(CI)(WD,AD,WA,WEA,DE,DC)" | Out-Null
    Write-Host "     ACL : RX + refus d'écriture (sans SYNCHRONIZE)."
}

function Set-PathReadWrite {
    param([string]$Name, [string]$Path)
    Write-Host "[7/7] $Path -> $Name lecture/écriture..." -ForegroundColor Cyan
    if (-not (Test-Path $Path)) {
        New-Item -ItemType Directory -Path $Path | Out-Null
    }
    icacls $Path /grant:r "${Name}:(OI)(CI)M" | Out-Null
    Write-Host "     ACL : Modify."
}

function Show-Summary {
    param([string]$Name, [string]$IP)
    Write-Host ""
    Write-Host "== Verification =="
    Get-Service sshd | Format-Table Name, Status, StartType -AutoSize
    Get-NetFirewallRule -DisplayName "*jarvis*" | Format-Table DisplayName, Enabled, Direction, Action -AutoSize
    Write-Host "Test depuis CT 109 :"
    Write-Host "  ssh -i ~/.ssh/id_ed25519_tour -o IdentitiesOnly=yes $Name@192.168.50.40 whoami"
    Write-Host ""
    Write-Host "Termine. Aucun mot de passe conserve. La seule entree pour $Name : cle SSH ci-dessus, depuis $IP." -ForegroundColor Green
}

Require-WindowsPowerShell5
Require-Admin
Ensure-OpenSSH
Ensure-User               -Name $Username
Set-JarvisAuthorizedKeys  -Name $Username -Key $AuthorizedKey
Update-SshdConfig         -Name $Username
Set-FirewallRule          -IP $AllowedIP
Set-PathReadOnly          -Name $Username -Path $ReadOnlyPath
Set-PathReadWrite         -Name $Username -Path $SandboxPath
Show-Summary              -Name $Username -IP $AllowedIP
