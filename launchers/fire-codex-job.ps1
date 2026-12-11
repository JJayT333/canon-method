<#
fire-codex-job.ps1: run one card as a headless Codex job, on the Codex app's own engine and the owner's own ChatGPT plan login.
First written 2026-10-28, so that the owner never dispatches a job by hand.

  pwsh -NoProfile -File fire-codex-job.ps1 -Card <CARD.md full path> -Cwd <folder the job works in> [-Model gpt-6.2-astra] [-Name <short>] [-Memories] [-ReadOnly] [-AllowMerge] [-SkipCardCheck] [-DryRun] [-GateRepo <product checkout>] [-CodexHome <a second Codex home>]

The job reads its card, works in -Cwd (the product worktree for a fix, the canon worktree for a check), and writes its record next to the card.
Its transcript lands in the card folder's evidence/CODEX.log; the last message in CODEX-LAST.md; exit code and timing in CODEX-RUN.md.
The engine is the newest Codex app engine that has codex.exe (the standalone 0.153.4 refuses the plan's models). Sandbox from ~/.codex/config.toml.
Memories are off by default through a per-run config override. A checker card must never pass -Memories.
The card checker refuses failing cards before engine discovery. A one-form card is also compared with this launch: -Model must be the card's builder (its reviewer with -ReadOnly), and a build starts only on the card's branch, at its Base, in a clean checkout.
-SkipCardCheck starts no worker. It is accepted only with -DryRun, to try the gates alone.
After the worker ends the card is compared with what it left; an open return check makes the exit code nonzero.
-DryRun checks the card without starting Codex. The receipt records the result and any override.
A retry keeps the earlier receipt: it is appended to CODEX-RUN-HISTORY.md beside the receipt before the receipt is replaced.
Explicit gate marks run tools/landed_gate.py, including on -DryRun and -SkipCardCheck.
Marks anywhere are shell\build.ps1, Setup-version.exe, /D= followed by a drive letter and colon, or final check; -AllowMerge on the fire also gates.
AllowMerge requires GATE TARGET: <branch> at <head> and LANDS: <branch> at <head> (comma-separated pairs or repeated lines).
Every gated card requires GATE TARGET: <branch> at <head>. Mentions and prohibitions still gate; missing or malformed targets fail closed.
GATE EXCEPTION: overrides only OPEN rows, never gate errors.
-GateRepo defaults to the read-only product checkout; it permits disposable fixture repositories in tests.
-AllowMerge (added 2026-11-03) drops the standing "Never merge" phrase for one job whose card is a merge lane: the job may merge into the branch its card names, never into main. The receipt records the switch.
The prompt is saved to evidence/PROMPT.txt and sent through stdin, followed by EOF.
#>
param(
  [Parameter(Mandatory = $true)] [string] $Card,
  [Parameter(Mandatory = $true)] [string] $Cwd,
  [string] $Model = '',
  [string] $Name = '',
  [switch] $Memories,
  [switch] $ReadOnly,
  [switch] $AllowMerge,
  [switch] $SkipCardCheck,
  [switch] $DryRun,
  [string] $CodexHome = '',
  [string] $GateRepo = '',
  [string] $GateJournalRoot = '',
  # One sentence naming anything this job must never touch, such as a live checkout or ports in use. Goes into the worker's prompt as written.
  [string] $FenceLine = ''
)
function Get-ClosingHousekeepingVerdict([string] $OutputFile) {
  if (-not (Test-Path -LiteralPath $OutputFile -PathType Leaf)) { return $null }
  $text = Get-Content -LiteralPath $OutputFile -Raw
  if ($null -eq $text) { return $null }
  # The verdict is the last non-empty line, or the last one before a final STATUS line.
  $lines = @($text -split '
?
' | Where-Object { $_.Trim() -ne '' })
  if ($lines.Count -gt 0 -and $lines[-1] -cmatch '^STATUS:') { $lines = @($lines | Select-Object -SkipLast 1) }
  if ($lines.Count -gt 0 -and $lines[-1].Trim() -ceq 'ACCEPTED, HOUSEKEEPING OPEN') {
    return 'ACCEPTED, HOUSEKEEPING OPEN'
  }
  return $null
}
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'pwsh 7 required' }
if (-not (Test-Path $Card)) { throw "card not found: $Card" }
if (-not (Test-Path $Cwd)) { throw "working folder not found: $Cwd" }
$cardDir = Split-Path -Parent (Resolve-Path $Card)
if ($Name -eq '') { $Name = Split-Path -Leaf $cardDir }
$evidence = Join-Path $cardDir 'evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$log = Join-Path $evidence 'CODEX.log'
$last = Join-Path $cardDir 'CODEX-LAST.md'
$run = Join-Path $cardDir 'CODEX-RUN.md'
$history = Join-Path $cardDir 'CODEX-RUN-HISTORY.md'
# A retry keeps the refused attempt: the earlier receipt is saved to the history file before the receipt is replaced.
foreach ($receiptFile in $run, $history) {
  $item = Get-Item -LiteralPath $receiptFile -Force -ErrorAction SilentlyContinue
  if ($item -and ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
    Write-Error "Not a plain file: $receiptFile. Replace it with a plain file in the card folder. No Codex started." -ErrorAction Continue
    exit 1
  }
}
if (Test-Path -LiteralPath $run -PathType Leaf) {
  "## earlier attempt`n`n$(Get-Content -LiteralPath $run -Raw)" | Add-Content -LiteralPath $history
}
$start = Get-Date
$checkStatus = if ($SkipCardCheck) { 'skipped' } else { 'checking' }
"# Codex job $Name`n- card: $Card`n- cwd: $Cwd`n- card check: $checkStatus`n- card check skipped: $($SkipCardCheck.IsPresent.ToString().ToLowerInvariant())`n- started: $($start.ToString('yyyy-MM-dd HH:mm'))" | Set-Content -LiteralPath $run
$cardText = Get-Content -LiteralPath $Card -Raw
# The launch state is kept outside the card folder, which the worker may write, until the return check has read it.
$snapshot = Join-Path ([System.IO.Path]::GetTempPath()) ('canon-launch-' + [guid]::NewGuid().ToString('N') + '.json')
if ($SkipCardCheck -and -not $DryRun) {
  "- card check result: refused (-SkipCardCheck starts no worker; it is accepted only with -DryRun)`n- execution: failed (no Codex started)" | Add-Content -LiteralPath $run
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
      $checkOutput += 'Card changed during the card check. No Codex started.'
    }
  } catch {
    $checkStatus = 'failed'
    $checkOutput += $_.Exception.Message
  }
  $checkOutput | ForEach-Object { Write-Host $_; "  $_" | Add-Content -LiteralPath $run }
  "- card check result: $checkStatus" | Add-Content -LiteralPath $run
  if ($checkStatus -ne 'passed') {
    '- execution: failed (card check; no Codex started)' | Add-Content -LiteralPath $run
    Write-Error 'Card check failed. No Codex started.' -ErrorAction Continue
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
      if ($exceptions.Count -ne 1) {
        throw 'GATE EXCEPTION needs exactly one line.'
      }
      $gateException = $exceptions[0].Value.Trim()
      "- $gateException" | Add-Content -LiteralPath $run
    }
    $gateTarget = $gateRequest.target
    if (-not $gateTarget) { throw 'Gated card needs GATE TARGET: <branch> at <head>.' }
    "- landed gate repo: $GateRepo`n- landed gate target: $gateTarget" | Add-Content -LiteralPath $run
    $landedGate = Join-Path $PSScriptRoot '..\tools\landed_gate.py'
    if (-not (Test-Path -LiteralPath $landedGate -PathType Leaf)) { throw "Landed gate missing: $landedGate" }
    $gatePython = Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe'
    if (-not (Test-Path -LiteralPath $gatePython -PathType Leaf)) { throw "Landed gate Python missing: $gatePython" }
    $gateArgs = @($landedGate, '--repo', $GateRepo, '--target', $gateTarget, '--journal-root', $GateJournalRoot)
    foreach ($landingHead in $gateRequest.lands) { $gateArgs += @('--lands', $landingHead) }
    if ($gateException) { $gateArgs += @('--exception', $gateException) }
    $gateOutput = @(& $gatePython @gateArgs 2>&1 | ForEach-Object { "$_" })
    $gateExit = $LASTEXITCODE
    if ((Get-Content -LiteralPath $Card -Raw) -cne $cardText) { throw 'Card changed during the landed gate. No Codex started.' }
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
    "- landed gate result: failed (exit $gateExit)`n- execution: failed (landed gate; no Codex started)" | Add-Content -LiteralPath $run
    Write-Error 'Landed gate failed. No Codex started.' -ErrorAction Continue
    exit 1
  }
} else {
  '- landed gate: not required' | Add-Content -LiteralPath $run
}
if ($DryRun) {
  '- execution: dry run (no Codex started)' | Add-Content -LiteralPath $run
  exit 0
}
$engine = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'OpenAI\Codex\bin') -Directory | ForEach-Object { Join-Path $_.FullName 'codex.exe' } | Where-Object { Test-Path $_ } | Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
if (-not $engine) { throw 'no Codex app engine found' }
Remove-Item Env:ANTHROPIC_API_KEY, Env:ANTHROPIC_AUTH_TOKEN, Env:ANTHROPIC_BASE_URL, Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
# -CodexHome (added 2026-11-19, when a second account became available):
# run this job under another Codex home (its own login, its own config.toml), so the ChatGPT plan login in ~/.codex is never switched.
# The home must already hold auth.json (the owner's own login there) and config.toml; the job's process alone gets CODEX_HOME.
if ($CodexHome -ne '') {
  foreach ($need in @('auth.json', 'config.toml')) {
    if (-not (Test-Path -LiteralPath (Join-Path $CodexHome $need) -PathType Leaf)) { throw "Codex home $CodexHome has no $need" }
  }
  $env:CODEX_HOME = $CodexHome
  "- codex home: $CodexHome (this job only)" | Add-Content -LiteralPath $run
}
$mergeLine = if ($AllowMerge) { "Merging is allowed for this job only into the branch your card names (the card governs); never merge into main, never push to main, never push to GitHub." } else { "Never merge, never push to main, never push to GitHub." }
$role = if ($ReadOnly) { 'read-only reviewer' } else { 'builder' }
$taskLine = if ($ReadOnly) { "Read it whole. You are the independent reviewer of the builder's delivery in $Cwd, not the builder: do none of the work. Check each numbered outcome yourself, in the way its tag says, and try one plausible failure, before you read the builder's own conclusions. Return your review as JSON with brief (the card fingerprint), revision (the full commit you checked), results (one per outcome: item, status passed or failed or unrun, check, observed) and remaining (anything else still open)." } else { 'Read it whole and do it.' }
$footerLine = if ($ReadOnly) { "READ-ONLY REVIEW: change, create or delete no file in $Cwd and do not commit, merge or push. Write only inside $cardDir." } else { 'End your final message with one line: UNFINISHED_ITEMS: NONE. If anything on the card is unfinished or skipped, write UNFINISHED_ITEMS: and then list each item in your own words.' }
$prompt = "You are $(if ($Model) { $Model } else { 'the Codex default model' }), running headless from Canon as the $role on this card. Your card is the file $Card. $taskLine Your record folder is $cardDir (write OUTPUT.md there in your first minute with STATUS: RUNNING as its last line, append each part the moment it is done, STATUS last). You are working in $Cwd. $FenceLine $mergeLine No em-dashes. $footerLine"
$promptFile = Join-Path $evidence 'PROMPT.txt'
Set-Content -LiteralPath $promptFile -Value $prompt -NoNewline -Encoding utf8
"- engine: $engine ($((& $engine --version 2>&1 | Select-Object -First 1)))`n- model: $(if ($Model) { $Model } else { 'config default' })`n- memories: $($Memories.IsPresent.ToString().ToLowerInvariant()) (per-run features.memories override)`n- allow merge: $($AllowMerge.IsPresent.ToString().ToLowerInvariant())`n- stdin: prompt from evidence/PROMPT.txt, then closed" | Add-Content -LiteralPath $run

$engineArgs = @('exec', '--cd', $Cwd, '--skip-git-repo-check', '--output-last-message', $last, '-c', "features.memories=$($Memories.IsPresent.ToString().ToLowerInvariant())")
if ($Model -ne '') { $engineArgs += @('--model', $Model) }
$engineArgs += '-'
$actualModelHeader = $null
Get-Content -LiteralPath $promptFile -Raw | & $engine @engineArgs 2>&1 | ForEach-Object {
  $line = "$_"
  if (-not $actualModelHeader -and $line -match '^model:\s+\S+') {
    $actualModelHeader = $line
    "- actual engine model header: $actualModelHeader" | Add-Content -Path $run
  }
  $line
} | Tee-Object -FilePath $log | Out-Null
$code = $LASTEXITCODE
$verdict = Get-ClosingHousekeepingVerdict (Join-Path $cardDir 'OUTPUT.md')
if ($verdict) { "- verdict: $verdict" | Add-Content -LiteralPath $run }
if (-not $actualModelHeader) { '- actual engine model header: unavailable (engine did not emit one)' | Add-Content -Path $run }
# The return check: the card against what the worker left (branch, file lists, its own unfinished items).
$finishArgs = @((Join-Path $PSScriptRoot '..\tools\card_check.py'), $Card, '--form', 'auto', '--finish', $Cwd, '--last', $last)
$finishArgs += @('--snapshot', $snapshot)   # a one-form card with no launch state left is an open return, never a skipped check
if ($ReadOnly) { $finishArgs += '--read-only' }
$finishOutput = @(& python @finishArgs 2>&1 | ForEach-Object { "$_" })
$finishExit = $LASTEXITCODE
$finishOutput | ForEach-Object { "  $_" | Add-Content -LiteralPath $run }
"- return check: $(if ($finishExit -eq 0) { 'passed' } else { 'open' })" | Add-Content -LiteralPath $run
if ($finishExit -ne 0 -and $code -eq 0) { $code = 1 }
if (Test-Path -LiteralPath $snapshot -PathType Leaf) { Move-Item -LiteralPath $snapshot -Destination (Join-Path $evidence 'CODEX-LAUNCH-STATE.json') -Force }
$end = Get-Date
"- ended: $($end.ToString('yyyy-MM-dd HH:mm'))`n- minutes: $([math]::Round(($end - $start).TotalMinutes, 1))`n- exit code: $code" | Add-Content -Path $run
exit $code
