<#
Reports the state of a Windows device as JSON for the ClinicReady register.
Read-only: it changes nothing and sends nothing. Review the output, then paste it into the console.
Run in an elevated PowerShell so that BitLocker can be read:  .\endpoint-check.ps1 -AssetTag CR-001
#>
param(
  [Parameter(Mandatory)]
  [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9 _-]{1,23}$')]
  [string]$AssetTag
)
$ErrorActionPreference = 'Stop'

$os = Get-CimInstance Win32_OperatingSystem

$encrypted = $false
try { $encrypted = (Get-BitLockerVolume -MountPoint $env:SystemDrive).ProtectionStatus -eq 'On' }
catch { Write-Warning 'BitLocker could not be read. Run as administrator. Reported as not encrypted.' }

# Machine inactivity limit set by policy, in seconds. Zero or missing means no enforced lock.
$policy = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -ErrorAction SilentlyContinue
$screenLock = [int]($policy.InactivityTimeoutSecs) -gt 0

# dsregcmd prints an MDM address when the device is enrolled.
$managed = [bool]((dsregcmd /status) -match 'MdmUrl\s*:\s*https')

$form = if (Get-CimInstance Win32_Battery) { 'laptop' } else { 'desktop' }

[ordered]@{
  asset_tag   = $AssetTag
  form        = $form
  os          = 'Windows'
  os_version  = $os.Version
  encrypted   = [bool]$encrypted
  screen_lock = $screenLock
  managed     = $managed
} | ConvertTo-Json -Compress
