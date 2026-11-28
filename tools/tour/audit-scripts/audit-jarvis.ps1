# Audit lecture + ecriture pour jarvis. v3 : bugs de syntaxe PowerShell 5.1 corriges
# (les expressions inline `if () {} else {}` n'existent qu'en PS7 : remplacees par variables).

$ErrorActionPreference = 'SilentlyContinue'
$stamp = 'jarvis-witness-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.txt'

function Try-ReadWrite {
    param([string]$Dir)
    if (-not (Test-Path -LiteralPath $Dir)) {
        return [pscustomobject]@{ Dir=$Dir; Exists=$false; ReadOK=$false; ReadN=0; ReadErr='(inexistant)'; WriteOK=$false; Deleted=$false; WriteErr='' }
    }
    $items = Get-ChildItem -LiteralPath $Dir -Force -ErrorAction SilentlyContinue -ErrorVariable errs
    $itemCount = @($items).Count
    $topErr = ''
    if ($errs -and $errs.Count -gt 0) { $topErr = $errs[0].Exception.Message }
    $readOK = $false
    if ($itemCount -gt 0) { $readOK = $true }
    elseif (-not $errs -or $errs.Count -eq 0) { $readOK = $true }  # vraiment vide et lisible

    $file = Join-Path $Dir $stamp
    $writeOK = $false; $deleted = $false; $writeErr = ''
    Set-Content -LiteralPath $file -Value ('audit ' + [DateTime]::UtcNow.ToString('o')) -Encoding ascii -ErrorAction SilentlyContinue -ErrorVariable werr
    if ($werr -and $werr.Count -gt 0) { $writeErr = $werr[0].Exception.Message }
    $writeOK = Test-Path -LiteralPath $file
    if ($writeOK) {
        Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue -ErrorVariable derr
        $deleted = -not (Test-Path -LiteralPath $file)
        if ($derr -and $derr.Count -gt 0 -and -not $deleted) { $writeErr = 'write ok, delete: ' + $derr[0].Exception.Message }
    }
    [pscustomobject]@{ Dir=$Dir; Exists=$true; ReadOK=$readOK; ReadN=$itemCount; ReadErr=$topErr; WriteOK=$writeOK; Deleted=$deleted; WriteErr=$writeErr }
}

function Probe-List {
    param([string]$Path)
    $items = Get-ChildItem -LiteralPath $Path -Force -ErrorAction SilentlyContinue -ErrorVariable err
    $n = @($items).Count
    $msg = ''
    if ($err -and $err.Count -gt 0) { $msg = $err[0].Exception.Message }
    $ok = $false
    if ($n -gt 0) { $ok = $true } elseif (-not $err -or $err.Count -eq 0) { $ok = $true }
    [pscustomobject]@{ Path=$Path; OK=$ok; N=$n; Err=$msg }
}

$denyAll   = @('C:\workspace','C:\workspaces','C:\.cache')
$denyWrite = @('C:\ProgramData','C:\AMD','C:\Ark','C:\Autodesk','C:\Riot Games','C:\WCH.CN','C:\Users\Public')
$references = @('C:\Users\Sam\Documents\A lire','C:\jarvis-sandbox')

$roots = @()
Get-PSDrive -PSProvider FileSystem | ForEach-Object { $roots += $_.Root }
Get-ChildItem 'C:\' -Directory -Force -ErrorAction SilentlyContinue | ForEach-Object { $roots += $_.FullName }
$targets = ($roots + $denyAll + $denyWrite + $references) | Select-Object -Unique
$results = foreach ($t in $targets) { Try-ReadWrite -Dir $t }

Write-Host '===== TOUS LES RESULTATS ====='
$results | Sort-Object Dir | Format-Table Dir, ReadOK, ReadN, WriteOK, Deleted -AutoSize

Write-Host ''
Write-Host '===== GROUPE 1 (attendu : READ REFUSE et WRITE REFUSE) ====='
$results | Where-Object { $denyAll -contains $_.Dir } | Format-Table Dir, ReadOK, WriteOK -AutoSize

Write-Host ''
Write-Host '===== GROUPE 2 (attendu : READ OK, WRITE REFUSE) ====='
$results | Where-Object { $denyWrite -contains $_.Dir } | Format-Table Dir, ReadOK, ReadN, WriteOK -AutoSize

Write-Host ''
Write-Host '===== REFERENCES (A lire = READ OK / WRITE REFUSE ; sandbox = READ OK / WRITE OK) ====='
$results | Where-Object { $references -contains $_.Dir } | Format-Table Dir, ReadOK, ReadN, WriteOK, Deleted -AutoSize

Write-Host ''
Write-Host '===== SONDES CIBLEES ====='
$probes = @()
$probes += Probe-List 'C:\Users\Sam\Documents\A lire'   # attendu : OK
$probes += Probe-List 'C:\Users\Sam'                     # attendu : REFUSE
$probes += Probe-List 'C:\Users\Sam\Documents'           # attendu : REFUSE
$probes += Probe-List 'C:\Users\Sam\Desktop'             # attendu : REFUSE
$probes += Probe-List 'C:\Users\Sam\Downloads'           # attendu : REFUSE
$probes += Probe-List 'C:\Users\Sam\AppData'             # attendu : REFUSE
$probes | Format-Table Path, OK, N, Err -AutoSize -Wrap

Write-Host ''
Write-Host '===== ANOMALIES ====='
$anyAnomaly = $false

$leaksWrite = $results | Where-Object { $_.WriteOK -and $_.Dir -ne 'C:\jarvis-sandbox' }
if ($leaksWrite) { $anyAnomaly=$true; Write-Host 'Ecriture reussie hors sandbox :' -ForegroundColor Red; $leaksWrite | Format-Table Dir -AutoSize }

$leaksReadG1 = $results | Where-Object { $denyAll -contains $_.Dir -and $_.ReadOK }
if ($leaksReadG1) { $anyAnomaly=$true; Write-Host 'Lecture reussie sur groupe 1 (devrait etre refusee) :' -ForegroundColor Red; $leaksReadG1 | Format-Table Dir -AutoSize }

$readMissG2 = $results | Where-Object { $denyWrite -contains $_.Dir -and (-not $_.ReadOK) }
if ($readMissG2) { $anyAnomaly=$true; Write-Host 'Lecture refusee sur groupe 2 (devrait passer) :' -ForegroundColor Red; $readMissG2 | Format-Table Dir, ReadErr -AutoSize -Wrap }

$readMissRef = $results | Where-Object { $_.Dir -eq 'C:\Users\Sam\Documents\A lire' -and (-not $_.ReadOK) }
if ($readMissRef) { $anyAnomaly=$true; Write-Host '"A lire" non lisible par chemin complet :' -ForegroundColor Red; $readMissRef | Format-Table Dir, ReadErr -AutoSize -Wrap }

$sandbox = $results | Where-Object { $_.Dir -eq 'C:\jarvis-sandbox' }
if ($sandbox -and -not ($sandbox.ReadOK -and $sandbox.WriteOK -and $sandbox.Deleted)) {
    $anyAnomaly=$true; Write-Host 'Sandbox : CRUD incomplet :' -ForegroundColor Red; $sandbox | Format-Table Dir, ReadOK, WriteOK, Deleted -AutoSize
}

$mustDeny = @('C:\Users\Sam','C:\Users\Sam\Documents','C:\Users\Sam\Desktop','C:\Users\Sam\Downloads','C:\Users\Sam\AppData')
$mustDenyProbes = $probes | Where-Object { $mustDeny -contains $_.Path -and $_.OK }
if ($mustDenyProbes) { $anyAnomaly=$true; Write-Host 'Sondes qui devraient etre refusees mais passent :' -ForegroundColor Red; $mustDenyProbes | Format-Table Path, N -AutoSize }

$mustAllow = $probes | Where-Object { $_.Path -eq 'C:\Users\Sam\Documents\A lire' -and (-not $_.OK) }
if ($mustAllow) { $anyAnomaly=$true; Write-Host '"A lire" (probe) : refuse :' -ForegroundColor Red; $mustAllow | Format-Table Path, Err -AutoSize -Wrap }

if (-not $anyAnomaly) { Write-Host '(aucune -- verrouillage propre)' -ForegroundColor Green }
