<#
fire-agy-job.ps1: run one card as a headless Carbon, Neon or Opus job through Antigravity.

  pwsh -NoProfile -File fire-agy-job.ps1 -Card <CARD.md> -Cwd <worktree> -SettingsFile <trusted run JSON> [-NewSettings] [-Model gemini-4-neon-high] [-Name <short>] [-ReadOnly] [-AllowMerge] [-SkipCardCheck] [-DryRun] [-GateRepo <product checkout>]

-DryRun runs the card check, the landed gate and, when -SettingsFile is given, the settings check, and starts no engine.
A dry run without -SettingsFile says the settings were NOT CHECKED.
-NewSettings writes a new settings file at -SettingsFile from the card (reads, writes and denies only; no command grants),
never over an existing file, then checks it like any other; a file that fails the check is removed.
A retry keeps the earlier receipt: it is appended to AGY-RUN-HISTORY.md beside the receipt before the receipt is replaced.
#>
param(
  [Parameter(Mandatory = $true)] [string] $Card,
  [Parameter(Mandatory = $true)] [string] $Cwd,
  [string] $SettingsFile,
  [switch] $NewSettings,
  [string] $Model = 'gemini-4-neon-high',
  [string] $Name = '',
  [switch] $ReadOnly,
  [switch] $AllowMerge,
  [switch] $SkipCardCheck,
  [switch] $DryRun,
  [string] $GateRepo = '',
  [string] $GateJournalRoot = '',
  # One sentence naming anything this job must never touch, such as a live checkout or ports in use. Goes into the worker's prompt as written.
  [string] $FenceLine = ''
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'pwsh 7 required' }
if (-not (Test-Path -LiteralPath $Card -PathType Leaf)) { throw "card not found: $Card" }
if (-not (Test-Path -LiteralPath $Cwd -PathType Container)) { throw "working folder not found: $Cwd" }
$Card = (Resolve-Path -LiteralPath $Card).ProviderPath
$Cwd = (Resolve-Path -LiteralPath $Cwd).ProviderPath.TrimEnd('\')
$cardDir = Split-Path -Parent $Card
if ($Name -eq '') { $Name = Split-Path -Leaf $cardDir }
$evidence = Join-Path $cardDir 'evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$log = Join-Path $evidence 'AGY.log'
$last = Join-Path $cardDir 'AGY-LAST.md'
$run = Join-Path $cardDir 'AGY-RUN.md'
$history = Join-Path $cardDir 'AGY-RUN-HISTORY.md'
# A retry keeps the refused attempt: the earlier receipt is saved to the history file before the receipt is replaced.
foreach ($receiptFile in $run, $history) {
  $item = Get-Item -LiteralPath $receiptFile -Force -ErrorAction SilentlyContinue
  if ($item -and ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
    Write-Error "Not a plain file: $receiptFile. Replace it with a plain file in the card folder. No AGY job started." -ErrorAction Continue
    exit 1
  }
}
if (Test-Path -LiteralPath $run -PathType Leaf) {
  "## earlier attempt`n`n$(Get-Content -LiteralPath $run -Raw)" | Add-Content -LiteralPath $history
}
$start = Get-Date
$checkStatus = if ($SkipCardCheck) { 'skipped' } else { 'checking' }
"# Antigravity CLI job $Name`n- card: $Card`n- cwd: $Cwd`n- model: $Model`n- read-only: $($ReadOnly.IsPresent.ToString().ToLowerInvariant())`n- card check: $checkStatus`n- card check skipped: $($SkipCardCheck.IsPresent.ToString().ToLowerInvariant())`n- started: $($start.ToString('yyyy-MM-dd HH:mm'))" | Set-Content -LiteralPath $run
$cardText = Get-Content -LiteralPath $Card -Raw
# The launch state is kept outside the card folder, which the worker may write, until the return check has read it.
$snapshot = Join-Path ([System.IO.Path]::GetTempPath()) ('canon-launch-' + [guid]::NewGuid().ToString('N') + '.json')
if ($SkipCardCheck -and -not $DryRun) {
  "- card check result: refused (-SkipCardCheck starts no worker; it is accepted only with -DryRun)`n- execution: failed (no AGY job started)" | Add-Content -LiteralPath $run
  Write-Error '-SkipCardCheck starts no worker. Fix the card, or add -DryRun to try the gates alone.' -ErrorAction Continue
  exit 1
}
if (-not $SkipCardCheck) {
  $checkOutput = @()
  try {
    $checker = Join-Path $PSScriptRoot '..\tools\card_check.py'
    if (-not (Test-Path -LiteralPath $checker -PathType Leaf)) { throw "Card checker missing: $checker" }
    $checkArgs = @($checker, $Card, '--form', 'auto', '--start', $Cwd, "--model=$Model", '--snapshot', $snapshot)
    if ($ReadOnly) { $checkArgs += '--read-only' }
    if ($AllowMerge) { $checkArgs += '--allow-merge' }
    $checkOutput = @(& python @checkArgs 2>&1 | ForEach-Object { "$_" })
    $checkStatus = if ($LASTEXITCODE -eq 0) { 'passed' } else { 'failed' }
    if ($checkStatus -eq 'passed' -and (Get-Content -LiteralPath $Card -Raw) -cne $cardText) {
      $checkStatus = 'failed'
      $checkOutput += 'Card changed during the card check. No AGY job started.'
    }
  } catch {
    $checkStatus = 'failed'
    $checkOutput += $_.Exception.Message
  }
  $checkOutput | ForEach-Object { Write-Host $_; "  $_" | Add-Content -LiteralPath $run }
  "- card check result: $checkStatus" | Add-Content -LiteralPath $run
  if ($checkStatus -ne 'passed') {
    '- execution: failed (card check; no AGY job started)' | Add-Content -LiteralPath $run
    Write-Error 'Card check failed. No AGY job started.' -ErrorAction Continue
    exit 1
  }
} else {
  '- card check result: skipped (override)' | Add-Content -LiteralPath $run
}

$gateRequestError = $null
try {
  $gatePython = Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe'
  $checker = Join-Path $PSScriptRoot '..\tools\card_check.py'
  $requestArgs = @($checker, $Card, '--gate-request')
  if ($AllowMerge) { $requestArgs += '--allow-merge' }
  $requestOutput = @(& $gatePython @requestArgs 2>&1 | ForEach-Object { "$_" })
  if ($LASTEXITCODE -ne 0) { throw ($requestOutput -join "`n") }
  $gateRequest = ($requestOutput -join "`n") | ConvertFrom-Json
  $needsLandedGate = $gateRequest.required
} catch {
  $gateRequestError = $_.Exception.Message
  $needsLandedGate = $true
}
if ($needsLandedGate) {
  $gateExit = 2
  $gateOutput = @()
  $gateException = $null
  try {
    if ($gateRequestError) { throw $gateRequestError }
    $exceptions = @([regex]::Matches($cardText, '(?m)^GATE EXCEPTION:[^\r\n]*'))
    if ($exceptions.Count -gt 0) {
      if ($exceptions.Count -ne 1) { throw 'GATE EXCEPTION needs exactly one line.' }
      $gateException = $exceptions[0].Value.Trim()
      "- $gateException" | Add-Content -LiteralPath $run
    }
    $gateTarget = $gateRequest.target
    if (-not $gateTarget) { throw 'Gated card needs GATE TARGET: <branch> at <head>.' }
    "- landed gate repo: $GateRepo`n- landed gate target: $gateTarget" | Add-Content -LiteralPath $run
    $landedGate = Join-Path $PSScriptRoot '..\tools\landed_gate.py'
    if (-not (Test-Path -LiteralPath $landedGate -PathType Leaf)) { throw "Landed gate missing: $landedGate" }
    if (-not (Test-Path -LiteralPath $gatePython -PathType Leaf)) { throw "Landed gate Python missing: $gatePython" }
    $gateArgs = @($landedGate, '--repo', $GateRepo, '--target', $gateTarget, '--journal-root', $GateJournalRoot)
    foreach ($landingHead in $gateRequest.lands) { $gateArgs += @('--lands', $landingHead) }
    if ($gateException) { $gateArgs += @('--exception', $gateException) }
    $gateOutput = @(& $gatePython @gateArgs 2>&1 | ForEach-Object { "$_" })
    $gateExit = $LASTEXITCODE
    if ((Get-Content -LiteralPath $Card -Raw) -cne $cardText) { throw 'Card changed during the landed gate. No AGY job started.' }
  } catch {
    $gateExit = 2
    $gateOutput += $_.Exception.Message
  }
  $gateOutput | ForEach-Object { Write-Host $_; "  $_" | Add-Content -LiteralPath $run }
  if ($gateExit -eq 0) {
    '- landed gate result: passed' | Add-Content -LiteralPath $run
  } elseif ($gateExit -eq 1 -and $gateException) {
    '- landed gate result: exception (exit 1)' | Add-Content -LiteralPath $run
  } else {
    "- landed gate result: failed (exit $gateExit)`n- execution: failed (landed gate; no AGY job started)" | Add-Content -LiteralPath $run
    Write-Error 'Landed gate failed. No AGY job started.' -ErrorAction Continue
    exit 1
  }
} else {
  '- landed gate: not required' | Add-Content -LiteralPath $run
}

function Get-PermissionPath([string] $Path) {
  # Keep Win32 aliases, device paths, alternate streams and ambiguous rule syntax out of grants.
  $path = $Path.Replace('/', '\')
  if ($path -notmatch '^[A-Za-z]:\\[^\\]' -or $path.Substring(2) -match '[\x00-\x1f:*?~<>"|()[\]{}]' -or
      $path.Substring(3).Split('\') -match '^(?:$|\.{1,2}$|(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\.|$))|[ .]$') {
    throw "Expected an absolute, literal Windows path: $Path"
  }
  for ($entry = $path; $entry; $entry = [IO.Path]::GetDirectoryName($entry)) {
    $item = Get-Item -LiteralPath $entry -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
      throw "Permission paths cannot traverse links or junctions: $entry"
    }
  }
  return $path
}

function Test-InDirectory([string] $Path, [string] $Directory) {
  return $Path.Equals($Directory, [StringComparison]::OrdinalIgnoreCase) -or
    $Path.StartsWith($Directory + '\', [StringComparison]::OrdinalIgnoreCase)
}

function Get-NamedSources {
  $header = ($cardText -split '(?m)^## Done when[ \t]*\r?$', 2)[0]
  $sources = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  $lists = [regex]::Matches($header, '(?m)^Named source files:[ \t]*([^\r\n]*)')
  if ($lists.Count -gt 1) { throw 'State Named source files once.' }
  if ($lists.Count -eq 1) {
    $paths = ConvertFrom-Json -InputObject $lists[0].Groups[1].Value -NoEnumerate
    if ($paths -isnot [array] -or @($paths | Where-Object { $_ -isnot [string] }).Count) {
      throw 'Named source files must be a JSON array of absolute path strings.'
    }
    foreach ($path in $paths) { [void]$sources.Add((Get-PermissionPath $path)) }
  } else {
    # The existing wave cards cite a bare absolute path at the end of Sources or end that citation with '. Then'.
    $citations = [regex]::Matches($header, '(?m)^Sources:[^\r\n]*?[ \t]([A-Za-z]:[/\\][A-Za-z0-9_./\\-]+?)(?=\. Then[ \t]|[ \t]*\r?$)')
    foreach ($citation in $citations) { [void]$sources.Add($citation.Groups[1].Value.Replace('/', '\')) }
  }
  return ,$sources
}

function Read-SettingsObject([System.Text.Json.JsonElement] $Element, [string[]] $Keys) {
  if ($Element.ValueKind -ne 'Object') { throw 'Expected a JSON object.' }
  $result = [hashtable]::new([StringComparer]::Ordinal)
  foreach ($property in $Element.EnumerateObject()) {
    if ([Array]::IndexOf($Keys, $property.Name) -lt 0 -or $result.ContainsKey($property.Name)) {
      throw "Unexpected or repeated settings key: $($property.Name)"
    }
    $result[$property.Name] = $property.Value
  }
  return $result
}

function Test-NamedCommand([string] $Command, [string[]] $Owned) {
  # Antigravity 1.5.8+ compares the complete Windows command line for literal rules.
  # A review can use file tools. Approved shell commands may also run outside the sandbox.
  if ($ReadOnly) { return $false }
  $file = '[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*'
  if ($Command -cmatch '^(?:git (?:status(?: --short)?|diff(?: --check| --stat)?|rev-parse HEAD|log -1 --oneline)|npm (?:test|run (?:test|build|typecheck|lint|check))|npx tsc --noEmit|python recalc\.py --check)$') { return $true }
  if ($Command -cmatch "^(?:node --test|python -m pytest(?: -q)?|npx vitest (?:run|related))(?: $file)+(?: --run)?$") { return $true }
  if ($Command -cmatch '^git commit -m "\d{4}-\d{2}-\d{2} [A-Za-z0-9][A-Za-z0-9 .,_-]*"$') { return $true }
  if ($Command -cmatch "^git add --(?: $file)+$") {
    return @($Command.Substring(11).Split(' ') | Where-Object { [Array]::IndexOf($Owned, $_) -lt 0 }).Count -eq 0
  }
  return $false
}

function Assert-RunSettings([IO.FileStream] $Stream, [string] $Path, [string] $CanonRoot) {
  $ownedFiles = @()
  if (-not $ReadOnly -and $checkOutput -contains 'FORM: task') {
    $ownedLine = [regex]::Match($cardText, '(?m)^Owned files:[ \t]*(.+)$').Groups[1].Value
    $ownedFiles = @(ConvertFrom-Json -InputObject $ownedLine | Where-Object { $_ })
  }
  $roleOutput = if ($ReadOnly) { 'review.json' } else { 'DOC-LINES.md' }
  $recordFiles = @('OUTPUT.md', $roleOutput) | ForEach-Object { Join-Path $cardDir $_ }
  $allowedWrites = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  $allowedWrites.UnionWith([string[]](@($recordFiles) + @($ownedFiles | ForEach-Object { Join-Path $Cwd $_ })))
  $rulesFiles = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
  $rulesFiles.UnionWith([string[]](@('AGENTS.md', 'CLAUDE.md', 'GEMINI.md', 'docs\WORKER-RULES.md') | ForEach-Object { Join-Path $CanonRoot $_ }))
  $recordRoot = Join-Path $CanonRoot 'record'
  $namedSources = Get-NamedSources
  $document = [System.Text.Json.JsonDocument]::Parse($Stream)
  try {
    $settings = Read-SettingsObject $document.RootElement @('agentMode', 'toolPermission', 'allowNonWorkspaceAccess', 'permissions')
    if ($settings.agentMode.ValueKind -ne 'String' -or $settings.agentMode.GetString().Length -ne 0 -or
        $settings.toolPermission.ValueKind -ne 'String' -or
        -not $settings.toolPermission.GetString().Equals('request-review', [StringComparison]::Ordinal) -or
        $settings.allowNonWorkspaceAccess.ValueKind -ne 'False' -or -not $settings.ContainsKey('permissions')) {
      throw 'Use default mode (agentMode ""), request-review and allowNonWorkspaceAccess false.'
    }
    $permissions = Read-SettingsObject $settings.permissions @('allow', 'ask', 'deny')
    if (-not $permissions.ContainsKey('allow')) { throw 'Supply a permissions.allow array, even if empty.' }
    $denies = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($list in $permissions.Keys) {
      if ($permissions[$list].ValueKind -ne 'Array') { throw "permissions.$list must be an array." }
      foreach ($rule in $permissions[$list].EnumerateArray()) {
        if ($rule.ValueKind -ne 'String' -or $rule.GetString() -cnotmatch '^(read_file|write_file|command|unsandboxed|read_url|execute_url|mcp)\(([^\r\n]+)\)$') {
          throw "Invalid permissions.$list rule."
        }
        $action, $target = $Matches[1], $Matches[2]
        if ($list -eq 'deny') { [void]$denies.Add($rule.GetString()) }
        if ($list -ne 'allow') {
          if ($action -in 'command', 'unsandboxed' -and $target.StartsWith('regex:', [StringComparison]::Ordinal)) {
            try {
              [void][regex]::new($target.Substring('regex:'.Length))
            } catch {
              throw "Invalid permissions.$list regular expression for ${action}: $target"
            }
          }
          continue
        }
        if ($action -eq 'command' -and (Test-NamedCommand $target $ownedFiles)) { continue }
        if ($action -notin 'read_file', 'write_file') { throw "Unscoped or unsupported approval: $($rule.GetString())" }
        $target = Get-PermissionPath $target
        if ($action -eq 'write_file') {
          if (-not $allowedWrites.Contains($target) -or (Test-Path -LiteralPath $target -PathType Container)) {
            throw "Write grant is outside assigned files: $target"
          }
          continue
        }
        if ((Test-InDirectory $target $Cwd) -or (Test-InDirectory $target $cardDir) -or $rulesFiles.Contains($target)) { continue }
        if ($namedSources.Contains($target) -and (Test-InDirectory $target $recordRoot) -and
            (Test-Path -LiteralPath $target -PathType Leaf)) { continue }
        throw "Read grant is outside the job and named Canon sources: $target"
      }
    }
    if (-not $denies.Contains("write_file($Path)")) { throw "Deny writes to the settings file: write_file($Path)" }
    if ($ReadOnly -and -not $denies.Contains("write_file($Cwd)")) { throw "A read-only launch requires write_file($Cwd) in permissions.deny." }
  } finally {
    $document.Dispose()
  }
}

function New-RunSettings([string] $Path, [string] $DeskRoot) {
  # Writes only grants Assert-RunSettings allows. Commands run repository code, so the coordinator adds them by hand.
  $ownedFiles = @()
  if (-not $ReadOnly -and $checkOutput -contains 'FORM: task') {
    $ownedLine = [regex]::Match($cardText, '(?m)^Owned files:[ \t]*(.+)$').Groups[1].Value
    $ownedFiles = @(ConvertFrom-Json -InputObject $ownedLine | Where-Object { $_ })
  }
  $recordRoot = Join-Path $DeskRoot 'record'
  $reads = [Collections.Generic.List[string]]::new()
  $reads.Add($Cwd)
  $reads.Add($cardDir)
  foreach ($rulesFile in 'AGENTS.md', 'CLAUDE.md', 'GEMINI.md', 'docs\WORKER-RULES.md') {
    $rulesPath = Join-Path $DeskRoot $rulesFile
    if (Test-Path -LiteralPath $rulesPath -PathType Leaf) { $reads.Add($rulesPath) }
  }
  foreach ($source in (Get-NamedSources)) {
    try { $source = Get-PermissionPath $source } catch { $source = $null }
    if ($source -and ((Test-InDirectory $source $Cwd) -or (Test-InDirectory $source $cardDir))) { continue }
    if ($source -and (Test-InDirectory $source $recordRoot) -and (Test-Path -LiteralPath $source -PathType Leaf)) {
      $reads.Add($source)
    } else {
      "- settings note: no read grant for a named source that is not one existing file under ${recordRoot}: $source" | Add-Content -LiteralPath $run
    }
  }
  $roleOutput = if ($ReadOnly) { 'review.json' } else { 'DOC-LINES.md' }
  $writes = @(@('OUTPUT.md', $roleOutput) | ForEach-Object { Join-Path $cardDir $_ }) +
    @($ownedFiles | ForEach-Object { (Join-Path $Cwd $_).Replace('/', '\') })
  $denies = @("write_file($Path)")
  if ($ReadOnly -or $ownedFiles.Count -eq 0) { $denies += "write_file($Cwd)" }
  $settings = [ordered]@{
    agentMode = ''
    toolPermission = 'request-review'
    allowNonWorkspaceAccess = $false
    permissions = [ordered]@{
      allow = [string[]](@($reads | ForEach-Object { "read_file($_)" }) + @($writes | ForEach-Object { "write_file($_)" }))
      deny = [string[]]$denies
    }
  }
  $bytes = [Text.UTF8Encoding]::new($false).GetBytes(($settings | ConvertTo-Json -Depth 4))
  # Check the bytes before anything exists at $Path, so a rejected file is never left there. The candidate
  # beside it is opened delete-on-close: Windows removes it when the handle closes, or refuses to open it at all.
  $candidate = [IO.FileStream]::new("$Path.$([guid]::NewGuid().ToString('N')).check", [IO.FileMode]::CreateNew,
    [IO.FileAccess]::ReadWrite, [IO.FileShare]::None, 4096, [IO.FileOptions]::DeleteOnClose)
  try {
    $candidate.Write($bytes, 0, $bytes.Length)
    $candidate.Position = 0
    Assert-RunSettings $candidate $Path $DeskRoot
  } finally { $candidate.Dispose() }
  # CreateNew never replaces a file that already exists.
  $stream = [IO.File]::Open($Path, 'CreateNew', 'Write', 'None')
  $script:createdSettings = $true
  try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
}

function Get-SettingsFix([string] $Message) {
  # One fix sentence for each settings refusal, chosen by the specific message.
  switch -Regex ($Message) {
    '^-NewSettings needs -SettingsFile' { return 'Pass -SettingsFile with the new file path under tools\carbon.' }
    '^-SettingsFile is required' { return 'Pass -SettingsFile with a file under tools\carbon, or add -NewSettings to have the launcher write one there.' }
    '^-NewSettings never overwrites' { return 'Choose a new file name, or drop -NewSettings and pass the existing file with -SettingsFile.' }
    '^Keep run settings under' { return 'Put the settings file under tools\carbon, never in the worktree, the card folder or Temp.' }
    '^Keep the card record separate' { return 'Put the card folder outside the worktree, and the worktree outside the card folder.' }
    '^Settings file not found' { return 'Correct the -SettingsFile path, or add -NewSettings to have the launcher write it there.' }
    '^Read grant is outside the job' { return "Name the file on the card's Named source files: line (one existing file under record), or copy it into the card folder; otherwise remove the grant." }
    '^Write grant is outside assigned files' { return "Grant writes only to OUTPUT.md and the role file beside the card and to the card's owned files; add the file to Owned files: if the worker must change it." }
    '^Unscoped or unsupported approval' { return 'Grant only the exact commands the launcher accepts (docs/CARDS.md, What the gates refuse); a read-only job gets none.' }
    '^Deny writes to the settings file' { return 'Add write_file(<settings file>) to permissions.deny.' }
    '^A read-only launch requires' { return 'Add write_file(<worktree>) to permissions.deny.' }
    '^Use default mode' { return 'Set agentMode to "", toolPermission to request-review and allowNonWorkspaceAccess to false.' }
    'cannot traverse links or junctions' { return 'Use the real folder path, not a link or junction.' }
    '^Expected an absolute, literal Windows path' { return 'Write each grant as one full literal path, such as C:\folder\file.md, with no wildcard, .. or special character.' }
    default { return 'Compare the file with the settings shape in tools\carbon\README.md, or write a fresh one with -NewSettings.' }
  }
}

$canonRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if ($SkipCardCheck -and $cardText -cmatch '(?m)^Builder:' -and $cardText -cmatch '(?m)^## Done when[ \t]*\r?$') {
  # A dry run with the card check skipped reads the form from the card text, as the checker would.
  $checkOutput = @('FORM: task')
}
if ($DryRun -and -not $SettingsFile -and -not $NewSettings) {
  "- settings: NOT CHECKED (no -SettingsFile given)`n- execution: dry run (no AGY job started)" | Add-Content -LiteralPath $run
  Write-Host 'Settings: NOT CHECKED (no -SettingsFile given). A real launch needs one.'
  exit 0
}
$settingsLock = $null
$createdSettings = $false
try {
  if ($NewSettings -and -not $SettingsFile) { throw '-NewSettings needs -SettingsFile with the path to write.' }
  if (-not $SettingsFile) { throw '-SettingsFile is required for a worker launch.' }
  $SettingsFile = Get-PermissionPath $SettingsFile
  $Cwd = Get-PermissionPath $Cwd
  $cardDir = Get-PermissionPath $cardDir
  if ((Test-InDirectory $cardDir $Cwd) -or (Test-InDirectory $Cwd $cardDir)) {
    throw 'Keep the card record separate from the worktree.'
  }
  $commonDir = & git -C $canonRoot rev-parse --path-format=absolute --git-common-dir 2>$null
  $deskRoot = if ($LASTEXITCODE -eq 0 -and (Split-Path -Leaf $commonDir) -eq '.git') {
    Split-Path -Parent ($commonDir.Replace('/', '\'))
  } else { $canonRoot }
  $trustedDir = Join-Path $deskRoot 'tools\carbon'
  if (-not (Test-InDirectory $SettingsFile $trustedDir) -or (Test-InDirectory $SettingsFile $Cwd) -or
      (Test-InDirectory $SettingsFile $cardDir) -or (Test-InDirectory $SettingsFile ([IO.Path]::GetTempPath().TrimEnd('\')))) {
    throw "Keep run settings under $trustedDir, outside the worktree, card record and temp."
  }
  if ($NewSettings) {
    if (Test-Path -LiteralPath $SettingsFile) { throw "-NewSettings never overwrites an existing file: $SettingsFile" }
    New-RunSettings $SettingsFile $deskRoot
    "- settings written: $SettingsFile (-NewSettings; reads, writes and denies only, no command grants)" | Add-Content -LiteralPath $run
  }
  if (-not (Test-Path -LiteralPath $SettingsFile -PathType Leaf)) { throw "Settings file not found: $SettingsFile" }
  # Hold the validated bytes against writes and replacement until the engine exits.
  $settingsLock = [IO.File]::Open($SettingsFile, 'Open', 'Read', 'Read')
  Assert-RunSettings $settingsLock $SettingsFile $deskRoot
  $settingsLock.Position = 0
  $settingsHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($settingsLock)).ToLowerInvariant()
  "- settings: $SettingsFile (SHA256 $settingsHash)" | Add-Content -LiteralPath $run
} catch {
  $reason = $_.Exception.Message
  if ($settingsLock) { $settingsLock.Dispose() }
  if ($createdSettings -and (Test-Path -LiteralPath $SettingsFile -PathType Leaf)) {
    # Generated bytes were checked before the file existed; this covers a file that fails the locked check after.
    try {
      Remove-Item -LiteralPath $SettingsFile -Force
      "- settings removed: $SettingsFile (it failed the settings check)" | Add-Content -LiteralPath $run
    } catch {
      "- settings NOT removed: $SettingsFile ($($_.Exception.Message)); delete it before the next launch" | Add-Content -LiteralPath $run
    }
  }
  $fix = Get-SettingsFix $reason
  "- settings refused: $reason`n- FIX: $fix`n- execution: failed (settings; no AGY job started)" | Add-Content -LiteralPath $run
  Write-Error "Settings refused: $reason" -ErrorAction Continue
  Write-Host "FIX: $fix"
  exit 1
}
if ($DryRun) {
  $settingsLock.Dispose()
  '- execution: dry run (no AGY job started)' | Add-Content -LiteralPath $run
  exit 0
}

$defaultAgy = Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe'
$agyCmd = if (Test-Path -LiteralPath $defaultAgy -PathType Leaf) { $defaultAgy } else {
  (Get-Command agy -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
$agyVersion = (& $agyCmd --version 2>&1 | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or "$agyVersion" -notmatch '^(\d+\.\d+\.\d+)(?:$|[-\s])' -or [version]$Matches[1] -lt [version]'1.5.8') {
  $settingsLock.Dispose()
  '- execution: failed (requires Antigravity 1.5.8+ for exact Windows command rules; no AGY job started)' | Add-Content -LiteralPath $run
  Write-Error 'Antigravity 1.5.8+ is required for exact Windows command rules.' -ErrorAction Continue
  exit 1
}
Remove-Item Env:ANTHROPIC_API_KEY, Env:ANTHROPIC_AUTH_TOKEN, Env:ANTHROPIC_BASE_URL, Env:ANTHROPIC_CUSTOM_HEADERS, Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
$env:npm_config_update_notifier = 'false'
$env:npm_config_offline = 'true'
$env:PYTHONDONTWRITEBYTECODE = '1'

$mergeLine = if ($AllowMerge) { "Merging is allowed for this job only into the branch your card names (the card governs); never merge into main, never push to main, never push to GitHub." } else { "Never merge, never push to main, never push to GitHub." }
$role = if ($ReadOnly) { 'read-only reviewer' } else { 'builder' }
$taskLine = if ($ReadOnly) { "READ-ONLY REVIEW: The CLI starts outside the review target. Read the target by absolute path. Do NOT edit, create, or delete any file in the worktree and do NOT commit, merge, or push. Write ONLY permitted outputs inside $cardDir. Check each numbered outcome yourself as its tag says, and try one plausible failure before reading the builder's conclusions. Return JSON with brief (the card fingerprint), revision (the full commit you checked), results (one per outcome: item, status passed or failed or unrun, check, observed) and remaining (anything else still open)." } else { 'Carry out the card.' }
$footerLine = if ($ReadOnly) { '' } else { 'End your final message with one line: UNFINISHED_ITEMS: NONE. If anything on the card is unfinished or skipped, write UNFINISHED_ITEMS: and then list each item in your own words.' }
$dispatch = Join-Path $cardDir 'DISPATCH.md'
$readFirst = "For your first tool call, use the file reader alone to read '$Card' in full."
if (Test-Path -LiteralPath $dispatch -PathType Leaf) {
  $readFirst += " Next use the file reader alone to read '$dispatch' in full."
  $fileIndex = Join-Path $cardDir 'reference\PRODUCT-FILES.txt'
  if (Test-Path -LiteralPath $fileIndex -PathType Leaf) {
    $readFirst += " The file index is in this card record at '$fileIndex'."
  } else {
    $readFirst += ' Use the file index in the card record if the dispatch lists one.'
  }
}
$terminal = if ($ReadOnly) {
  'Use file tools throughout.'
} else {
  @(
    'When a terminal is needed, send one exact approved command per call.'
    'Run worktree-root commands from the launch directory.'
    "For a check that needs a different directory, use the terminal tool's working-directory field if available. Otherwise leave that check to Sol."
    'Do not chain commands or add wrappers or flags.'
  ) -join ' '
}
$output = Join-Path $cardDir 'OUTPUT.md'
$prompt = "$readFirst Use file tools for source reads, listings and progress updates. The launcher already checked the branch and base when required. Skip shell inventory and repeated Git verification. $terminal Leave unavailable checks to the coordinator. Record their exact commands and any observed refusal. Report only checks actually run and their results. You are $Model running headless from Canon as the $role. Worktree: '$Cwd'. Write progress to '$output' with STATUS: RUNNING as its last line, append each part the moment it is done, STATUS last. $taskLine $FenceLine $mergeLine Pure US-ASCII, zero em-dashes or en-dashes. $footerLine"
$promptFile = Join-Path $evidence 'PROMPT.txt'
Set-Content -LiteralPath $promptFile -Value $prompt -NoNewline -Encoding utf8

"- engine: $agyCmd ($agyVersion)`n- model: $Model`n- auth: local Antigravity CLI login (API key env vars stripped)`n- allow merge: $($AllowMerge.IsPresent.ToString().ToLowerInvariant())`n- mode: default, request-review, --sandbox, --print=<prompt>" | Add-Content -LiteralPath $run

$cliArgs = @(
  '--model', $Model,
  '--settings', $SettingsFile,
  '--sandbox',
  '--disable-slash-commands',
  '--print-timeout', '0s',
  "--print=$prompt"
)
$beforeHead = if ($ReadOnly) { (git --no-optional-locks -C $Cwd rev-parse HEAD 2>$null) } else { $null }
$beforeStatus = if ($ReadOnly) { ((git --no-optional-locks -C $Cwd status --porcelain 2>$null) -join "`n") } else { $null }

$engineCwd = $Cwd
if ($ReadOnly) {
  $engineCwd = [IO.Directory]::CreateTempSubdirectory('canon-agy-review-').FullName
}
"- engine workspace: $engineCwd" | Add-Content -LiteralPath $run
Push-Location -LiteralPath $engineCwd
$engineErrors = [Collections.Generic.List[string]]::new()
try {
  $lines = & $agyCmd @cliArgs 2>&1 | ForEach-Object {
    if ($_ -is [System.Management.Automation.ErrorRecord]) { $engineErrors.Add("$_") }
    "$_"
  } | Tee-Object -FilePath $log
  $code = $LASTEXITCODE
  [IO.File]::WriteAllLines($last, [string[]]@($lines | Select-Object -Last 80))
} finally {
  Pop-Location
  $settingsLock.Dispose()
}
$permissionRefusal = $engineErrors | Select-String -Pattern '^jetski: no output produced .*?a tool required the "([a-z_]+)" permission that headless mode cannot prompt for, so it was auto-denied\.' | Select-Object -First 1
if ($permissionRefusal) {
  "- execution: blocked by headless permission refusal ($($permissionRefusal.Matches[0].Groups[1].Value)); see evidence/AGY.log" | Add-Content -LiteralPath $run
  if ($code -eq 0) { $code = 1 }
}
if ($ReadOnly) {
  $afterHead = (git --no-optional-locks -C $Cwd rev-parse HEAD 2>$null)
  $afterStatus = ((git --no-optional-locks -C $Cwd status --porcelain 2>$null) -join "`n")
  if ($afterHead -cne $beforeHead -or $afterStatus -cne $beforeStatus) {
    "- TAINTED: read-only target $Cwd changed during the run" | Add-Content -LiteralPath $run
    if ($code -eq 0) { $code = 1 }
  }
}
# The return check: the card against what the worker left (branch, file lists, its own unfinished items).
$finishArgs = @((Join-Path $PSScriptRoot '..\tools\card_check.py'), $Card, '--form', 'auto', '--finish', $Cwd, '--last', $last)
$finishArgs += @('--snapshot', $snapshot)   # a one-form card with no launch state left is an open return, never a skipped check
if ($ReadOnly) { $finishArgs += '--read-only' }
$finishOutput = @(& python @finishArgs 2>&1 | ForEach-Object { "$_" })
$finishExit = $LASTEXITCODE
$finishOutput | ForEach-Object { "  $_" | Add-Content -LiteralPath $run }
"- return check: $(if ($finishExit -eq 0 -and -not $permissionRefusal) { 'passed' } else { 'open' })" | Add-Content -LiteralPath $run
if ($finishExit -ne 0 -and $code -eq 0) { $code = 1 }
if (Test-Path -LiteralPath $snapshot -PathType Leaf) { Move-Item -LiteralPath $snapshot -Destination (Join-Path $evidence 'AGY-LAUNCH-STATE.json') -Force }
$end = Get-Date
"- ended: $($end.ToString('yyyy-MM-dd HH:mm'))`n- minutes: $([math]::Round(($end - $start).TotalMinutes, 1))`n- exit code: $code" | Add-Content -LiteralPath $run
exit $code
