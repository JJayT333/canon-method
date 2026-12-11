<#
fire-claude-job.ps1: run one card as a headless Claude Code CLI job using the local Claude login.

  pwsh -NoProfile -File fire-claude-job.ps1 -Card <CARD.md full path> -Cwd <folder the job works in> [-Model claude-opus-5-5] [-Name <short>] [-ReadOnly] [-AllowMerge] [-ExtraAllowed <exact commands>] [-SkipCardCheck] [-DryRun] [-GateRepo <product checkout>]

A retry keeps the earlier receipt: it is appended to CLAUDE-RUN-HISTORY.md beside the receipt before the receipt is replaced.
#>
param(
  [Parameter(Mandatory = $true)] [string] $Card,
  [Parameter(Mandatory = $true)] [string] $Cwd,
  [string] $Model = 'claude-opus-5-5',
  [string] $Name = '',
  [switch] $ReadOnly,
  [switch] $AllowMerge,
  [string[]] $ExtraAllowed = @(),
  [switch] $SkipCardCheck,
  [switch] $DryRun,
  [string] $GateRepo = '',
  [string] $GateJournalRoot = '',
  [string[]] $ProductMarkers = @(),
  # One sentence naming anything this job must never touch, such as a live checkout or ports in use. Goes into the worker's prompt as written.
  [string] $FenceLine = ''
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'pwsh 7 required' }
if (-not (Test-Path -LiteralPath $Card -PathType Leaf)) { throw "card not found: $Card" }
if (-not (Test-Path -LiteralPath $Cwd -PathType Container)) { throw "working folder not found: $Cwd" }
$Card = (Resolve-Path -LiteralPath $Card).ProviderPath
$Cwd = (Resolve-Path -LiteralPath $Cwd).ProviderPath
$cardDir = Split-Path -Parent $Card
if ($Name -eq '') { $Name = Split-Path -Leaf $cardDir }
$evidence = Join-Path $cardDir 'evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$log = Join-Path $evidence 'CLAUDE.log'
$last = Join-Path $cardDir 'CLAUDE-LAST.md'
$run = Join-Path $cardDir 'CLAUDE-RUN.md'
$history = Join-Path $cardDir 'CLAUDE-RUN-HISTORY.md'
# A retry keeps the refused attempt: the earlier receipt is saved to the history file before the receipt is replaced.
foreach ($receiptFile in $run, $history) {
  $item = Get-Item -LiteralPath $receiptFile -Force -ErrorAction SilentlyContinue
  if ($item -and ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
    Write-Error "Not a plain file: $receiptFile. Replace it with a plain file in the card folder. No Claude started." -ErrorAction Continue
    exit 1
  }
}
if (Test-Path -LiteralPath $run -PathType Leaf) {
  "## earlier attempt`n`n$(Get-Content -LiteralPath $run -Raw)" | Add-Content -LiteralPath $history
}
$start = Get-Date
$checkStatus = if ($SkipCardCheck) { 'skipped' } else { 'checking' }
"# Claude job $Name`n- card: $Card`n- cwd: $Cwd`n- read-only: $($ReadOnly.IsPresent.ToString().ToLowerInvariant())`n- card check: $checkStatus`n- card check skipped: $($SkipCardCheck.IsPresent.ToString().ToLowerInvariant())`n- started: $($start.ToString('yyyy-MM-dd HH:mm'))" | Set-Content -LiteralPath $run
$cardText = Get-Content -LiteralPath $Card -Raw
$canMerge = $AllowMerge -and -not $ReadOnly
$gitDenied = @('push', 'reset', 'clean', 'stash', 'checkout', 'switch', 'fetch', 'pull', 'clone', 'ls-remote', 'submodule')
if ($ReadOnly) { $gitDenied += @('add', 'commit') }
if (-not $canMerge) { $gitDenied += 'merge' }
$networkDenied = @('curl', 'wget', 'Invoke-WebRequest', 'Invoke-RestMethod', 'iwr', 'irm', 'Start-BitsTransfer',
  'ssh', 'scp', 'sftp', 'ftp', 'tftp', 'telnet', 'nc', 'ncat', 'rsync', 'bitsadmin', 'certutil', 'gh')
foreach ($command in $ExtraAllowed) {
  # A single literal command, with forward slashes for paths and no shell or rule syntax.
  $words = @($command -split ' +')
  $executables = @($words | ForEach-Object { ($_ -split '/')[-1].ToLowerInvariant() -replace '\.(exe|cmd|bat|ps1|com)$', '' })
  $gitIndex = [Array]::IndexOf($executables, 'git')
  $gitVerb = [string]$words[$gitIndex + 1]
  $deniedGit = $gitIndex -ge 0 -and (!$gitVerb -or $gitVerb.StartsWith('-') -or $gitVerb -in $gitDenied -or
    ($gitVerb -eq 'branch' -and ($ReadOnly -or $command -cmatch '(?:^| )-[A-Za-z]*[dD][A-Za-z]*(?: |$)|(?:^| )--delete(?: |$)')))
  if ($command -notmatch '\A[A-Za-z0-9_./-][A-Za-z0-9 ._/=:+-]*\z' -or $deniedGit -or ($executables | Where-Object { $_ -in $networkDenied })) {
    '- execution: failed (refused -ExtraAllowed; use an exact command without wildcards, shell syntax, or denied Git or network commands; no Claude started)' | Add-Content -LiteralPath $run
    Write-Error 'Refused -ExtraAllowed. Use an exact command without wildcards, shell syntax, or denied Git or network commands.' -ErrorAction Continue
    exit 1
  }
}

# Match card_check.py's task form and legacy release marks before asking it to parse a gate request.
$oneForm = $cardText -cmatch '(?m)^Builder:' -and $cardText -cmatch '(?m)^## Done when[ \t]*\r?$'
# A product checkout is one that holds any folder named in -ProductMarkers (none by default). Its merges always need the landed gate.
$productCheckout = $false
foreach ($marker in $ProductMarkers) { if (Test-Path -LiteralPath (Join-Path $Cwd $marker) -PathType Container) { $productCheckout = $true } }
$hasGateTarget = $cardText -match '(?m)^GATE TARGET:'
$legacyReleaseGate = -not $oneForm -and
  $cardText -match 'shell[\\/]build\.ps1|Setup[-_ ]*v?\d+(?:\.\d+)*\.exe\b|/D=[A-Za-z]:|\bfinal\s+check\b'
$gateMerge = $AllowMerge -and (-not $oneForm -or $productCheckout -or $hasGateTarget)
# The launch state is kept outside the card folder, which the worker may write, until the return check has read it.
$snapshot = Join-Path ([System.IO.Path]::GetTempPath()) ('canon-launch-' + [guid]::NewGuid().ToString('N') + '.json')
if ($SkipCardCheck -and -not $DryRun) {
  "- card check result: refused (-SkipCardCheck starts no worker; it is accepted only with -DryRun)`n- execution: failed (no Claude started)" | Add-Content -LiteralPath $run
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
    if ($gateMerge) { $checkArgs += '--allow-merge' }
    $checkOutput = @(& python @checkArgs 2>&1 | ForEach-Object { "$_" })
    $checkStatus = if ($LASTEXITCODE -eq 0) { 'passed' } else { 'failed' }
    if ($checkStatus -eq 'passed' -and (Get-Content -LiteralPath $Card -Raw) -cne $cardText) {
      $checkStatus = 'failed'
      $checkOutput += 'Card changed during the card check. No Claude started.'
    }
  } catch {
    $checkStatus = 'failed'
    $checkOutput += $_.Exception.Message
  }
  $checkOutput | ForEach-Object { Write-Host $_; "  $_" | Add-Content -LiteralPath $run }
  "- card check result: $checkStatus" | Add-Content -LiteralPath $run
  if ($checkStatus -ne 'passed') {
    '- execution: failed (card check; no Claude started)' | Add-Content -LiteralPath $run
    Write-Error 'Card check failed. No Claude started.' -ErrorAction Continue
    exit 1
  }
} else {
  '- card check result: skipped (override)' | Add-Content -LiteralPath $run
}

$needsLandedGate = $false
if ($productCheckout -or $hasGateTarget -or $legacyReleaseGate) {
  $gateRequestError = $null
  try {
    $checker = Join-Path $PSScriptRoot '..\tools\card_check.py'
    $requestArgs = @($checker, $Card, '--gate-request')
    if ($gateMerge) { $requestArgs += '--allow-merge' }
    $requestOutput = @(& python @requestArgs 2>&1 | ForEach-Object { "$_" })
    if ($LASTEXITCODE -ne 0) { throw ($requestOutput -join "`n") }
    $gateRequest = ($requestOutput -join "`n") | ConvertFrom-Json
    $needsLandedGate = $gateRequest.required
  } catch {
    $gateRequestError = $_.Exception.Message
    $needsLandedGate = $true
  }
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
    $gateArgs = @($landedGate, '--repo', $GateRepo, '--target', $gateTarget, '--journal-root', $GateJournalRoot)
    foreach ($landingHead in $gateRequest.lands) { $gateArgs += @('--lands', $landingHead) }
    if ($gateException) { $gateArgs += @('--exception', $gateException) }
    $gateOutput = @(& python @gateArgs 2>&1 | ForEach-Object { "$_" })
    $gateExit = $LASTEXITCODE
    if ((Get-Content -LiteralPath $Card -Raw) -cne $cardText) { throw 'Card changed during the landed gate. No Claude started.' }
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
    "- landed gate result: failed (exit $gateExit)`n- execution: failed (landed gate; no Claude started)" | Add-Content -LiteralPath $run
    Write-Error 'Landed gate failed. No Claude started.' -ErrorAction Continue
    exit 1
  }
} else {
  '- landed gate: not required' | Add-Content -LiteralPath $run
}

if ($DryRun) {
  '- execution: dry run (no Claude started)' | Add-Content -LiteralPath $run
  exit 0
}

$claudeCmd = (Get-Command claude -ErrorAction Stop).Source
$claudeVersion = (& $claudeCmd --version 2>&1 | Select-Object -First 1)
Remove-Item Env:ANTHROPIC_API_KEY, Env:ANTHROPIC_AUTH_TOKEN, Env:ANTHROPIC_BASE_URL, Env:ANTHROPIC_CUSTOM_HEADERS, Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
$env:npm_config_update_notifier = 'false'
$env:npm_config_offline = 'true'
if ($ReadOnly) { $env:GIT_OPTIONAL_LOCKS = '0' }

$mergeLine = if ($canMerge) { "Merging is allowed for this job only into the branch your card names (the card governs); never merge into main, never push to main, never push to GitHub." } else { "Never merge, never push to main, never push to GitHub." }
$role = if ($ReadOnly) { 'read-only reviewer' } else { 'builder' }
$taskLine = if ($ReadOnly) { "Read it whole. You are the independent reviewer of the builder's delivery in $Cwd, not the builder: do none of the work. Check each numbered outcome yourself, in the way its tag says, and try one plausible failure, before you read the builder's own conclusions. Return your review as JSON with brief (the card fingerprint), revision (the full commit you checked), results (one per outcome: item, status passed or failed or unrun, check, observed) and remaining (anything else still open)." } else { 'Read it whole and do it.' }
$footerLine = if ($ReadOnly) { '' } else { 'End your final message with one line: UNFINISHED_ITEMS: NONE. If anything on the card is unfinished or skipped, write UNFINISHED_ITEMS: and then list each item in your own words.' }
$prompt = "You are $Model running headless from Canon as the $role on this card. Your card is the file $Card. $taskLine Your record folder is $cardDir (write OUTPUT.md there in your first minute with STATUS: RUNNING as its last line, append each part the moment it is done, STATUS last). You are working in $Cwd. $FenceLine $mergeLine Pure US-ASCII, zero em-dashes or en-dashes. $footerLine"
$promptFile = Join-Path $evidence 'PROMPT.txt'
Set-Content -LiteralPath $promptFile -Value $prompt -NoNewline -Encoding utf8

"- engine: $claudeCmd ($claudeVersion)`n- model: $Model`n- auth: local Claude Max login (API key env vars stripped)`n- allow merge: $($canMerge.ToString().ToLowerInvariant())`n- stdin: prompt from evidence/PROMPT.txt, then closed" | Add-Content -LiteralPath $run

function Claude-PathRule([string] $path) {
  # Claude's absolute file rules use //c/path on Windows and //path on POSIX.
  $normalized = $path.Replace('\', '/').TrimEnd('/') -replace '([\[\]*?])', '\$1'
  if ($normalized -match '^([A-Za-z]):(.*)$') {
    return "//$($Matches[1].ToLowerInvariant())$($Matches[2])/**"
  }
  return "/$normalized/**"
}

$canonRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$mode = if ($ReadOnly) { 'dontAsk' } else { 'acceptEdits' }
$allow = @("Read($(Claude-PathRule $canonRoot))", 'Grep', 'Glob', "Edit($(Claude-PathRule $cardDir))")
$commands = @('git status', 'git log', 'git diff', 'git show', 'git rev-parse', 'git ls-files')
if ($ReadOnly) {
  $commands += @('node --test', 'npm test')
} else {
  $allow += "Edit($(Claude-PathRule $Cwd))"
  $commands += @('git add', 'git commit', 'node', 'npm test', 'npm run')
  if ($canMerge) { $commands += 'git merge' }
}
$denied = @($gitDenied | ForEach-Object { "git $_" }) + @('git branch -D', 'git branch -d', 'git branch --delete', 'git -C') + $networkDenied
$deny = @()
foreach ($shellTool in @('Bash', 'PowerShell')) {
  $allow += $commands | ForEach-Object { "$shellTool($_)", "$shellTool($_ *)" }
  $allow += $ExtraAllowed | ForEach-Object { "$shellTool($_)" }
  $deny += $denied | ForEach-Object { "$shellTool($_)", "$shellTool($_ *)" }
  if ($ReadOnly) {
    $deny += @('git * --output*', 'git * --ext-diff*', 'git * --textconv*') | ForEach-Object { "$shellTool($_)" }
  }
}
# Write uses Edit's path rules. Do not inherit user, project or local permission grants.
$cliArgs = @('-p', '--model', $Model, '--output-format', 'json', '--permission-mode', $mode, '--permission-prompts', 'none',
  '--setting-sources=', '--strict-mcp-config', '--add-dir', $Cwd, '--add-dir', $cardDir,
  '--tools', 'Read', 'Grep', 'Glob', 'Edit', 'Write', 'Bash', 'PowerShell', '--allowedTools') + $allow + @('--disallowedTools') + $deny
ConvertTo-Json -InputObject $cliArgs | Set-Content -LiteralPath (Join-Path $evidence 'CLAUDE-ARGS.json') -Encoding utf8
$beforeHead = if ($ReadOnly) { (git --no-optional-locks -C $Cwd rev-parse HEAD 2>$null) } else { $null }
$beforeStatus = if ($ReadOnly) { ((git --no-optional-locks -C $Cwd status --porcelain 2>$null) -join "`n") } else { $null }
if ($ReadOnly) {
  $prompt = "READ-ONLY REVIEW: Do NOT edit, create, or delete any file in $Cwd and do NOT commit, merge, or push. Write ONLY inside $cardDir. $prompt"
  Set-Content -LiteralPath $promptFile -Value $prompt -NoNewline -Encoding utf8
}

Push-Location $Cwd
try {
  $lines = Get-Content -LiteralPath $promptFile -Raw | & $claudeCmd @cliArgs 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log
  $code = $LASTEXITCODE
} finally {
  Pop-Location
}
function Read-ClaudeJson([string] $text) {
  try { ConvertFrom-Json -InputObject $text -ErrorAction Stop } catch { return $null }
}
$result = Read-ClaudeJson ($lines -join "`n")
if ($result.type -ne 'result') {
  # Native stderr can be interleaved with Claude's single-line JSON result.
  $result = $lines | Where-Object { $_.TrimStart().StartsWith('{') } | ForEach-Object {
    Read-ClaudeJson $_
  } | Where-Object { $_.type -eq 'result' } | Select-Object -Last 1
}
if ($result.type -eq 'result') {
  Set-Content -LiteralPath $last -Value ([string]$result.result) -Encoding utf8
  foreach ($denial in $result.permission_denials) {
    $inputName = $denial.tool_input.command ?? $denial.tool_input.file_path ?? ''
    $description = ("$($denial.tool_name) $inputName" -replace '\s+', ' ').Trim()
    "- DENIED: $description" | Add-Content -LiteralPath $run
  }
  if ($result.is_error -and $code -eq 0) { $code = 1 }
} else {
  Set-Content -LiteralPath $last -Value '' -Encoding utf8
  '- execution: failed (Claude returned no JSON result; see evidence/CLAUDE.log)' | Add-Content -LiteralPath $run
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
"- return check: $(if ($finishExit -eq 0) { 'passed' } else { 'open' })" | Add-Content -LiteralPath $run
if ($finishExit -ne 0 -and $code -eq 0) { $code = 1 }
if (Test-Path -LiteralPath $snapshot -PathType Leaf) { Move-Item -LiteralPath $snapshot -Destination (Join-Path $evidence 'CLAUDE-LAUNCH-STATE.json') -Force }
$end = Get-Date
"- ended: $($end.ToString('yyyy-MM-dd HH:mm'))`n- minutes: $([math]::Round(($end - $start).TotalMinutes, 1))`n- exit code: $code" | Add-Content -LiteralPath $run
exit $code
