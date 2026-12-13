#Requires -Version 5.1
#Requires -RunAsAdministrator
[CmdletBinding()]
param([string]$OutputPath = "$env:USERPROFILE\Documents\IIS-Inventory")
$ErrorActionPreference = 'Stop'
Import-Module WebAdministration
$root = Join-Path $OutputPath ('IIS-Inventory-{0}-{1}' -f $env:COMPUTERNAME,(Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $root -Force | Out-Null
$warnings = New-Object 'System.Collections.Generic.List[string]'
function Collect($Name,[scriptblock]$Action) {
    try { & $Action } catch { $warnings.Add("${Name}: $($_.Exception.Message)") }
}
$inventory = [ordered]@{}
$inventory.Server = @(Collect Server {
    $os = Get-CimInstance Win32_OperatingSystem
    $iis = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\InetStp'
    [pscustomobject]@{ ComputerName=$env:COMPUTERNAME; CapturedUtc=(Get-Date).ToUniversalTime().ToString('o'); OS=$os.Caption; OSVersion=$os.Version; IISVersion=$iis.VersionString }
})
$sites = @(Get-Website)
$inventory.Websites = @(foreach ($s in $sites) {
    [pscustomobject]@{ Name=$s.Name; ID=$s.ID; State=[string]$s.State; PhysicalPath=$s.PhysicalPath; ApplicationPool=$s.ApplicationPool; AutoStart=$s.ServerAutoStart; LogDirectory=$s.LogFile.Directory; LogFormat=[string]$s.LogFile.LogFormat; LogEnabled=$s.LogFile.Enabled }
})
$inventory.Bindings = @(foreach ($s in $sites) { Collect "Bindings/$($s.Name)" {
    foreach ($b in (Get-WebBinding -Name $s.Name)) {
        $hash = if ($b.certificateHash -is [byte[]]) { [BitConverter]::ToString($b.certificateHash).Replace('-','') } else { [string]$b.certificateHash }
        [pscustomobject]@{ Site=$s.Name; Protocol=$b.protocol; Binding=$b.bindingInformation; SSLFlags=$b.sslFlags; CertificateThumbprint=$hash; CertificateStore=$b.certificateStoreName }
    }
} })
$inventory.ApplicationPools = @(Collect ApplicationPools {
    foreach ($p in (Get-ChildItem IIS:\AppPools)) {
        [pscustomobject]@{ Name=$p.Name; State=(Get-WebAppPoolState -Name $p.Name).Value; Runtime=$p.managedRuntimeVersion; Pipeline=[string]$p.managedPipelineMode; IdentityType=[string]$p.processModel.identityType; UserName=$p.processModel.userName; Enable32Bit=$p.enable32BitAppOnWin64; StartMode=[string]$p.startMode; AutoStart=$p.autoStart; IdleTimeout=[string]$p.processModel.idleTimeout; MaxProcesses=$p.processModel.maxProcesses; LoadUserProfile=$p.processModel.loadUserProfile; RecycleInterval=[string]$p.recycling.periodicRestart.time; RecycleSchedule=(@($p.recycling.periodicRestart.schedule.Collection | ForEach-Object { $_.value }) -join ', '); PrivateMemoryKB=$p.recycling.periodicRestart.privateMemory; RapidFailProtection=$p.failure.rapidFailProtection; QueueLength=$p.queueLength }
    }
})
$inventory.Applications = @(foreach ($s in $sites) { Collect "Applications/$($s.Name)" {
    [pscustomobject]@{ Site=$s.Name; Path='/'; PhysicalPath=$s.PhysicalPath; ApplicationPool=$s.ApplicationPool }
    foreach ($a in (Get-WebApplication -Site $s.Name)) { [pscustomobject]@{ Site=$s.Name; Path=$a.Path; PhysicalPath=$a.PhysicalPath; ApplicationPool=$a.ApplicationPool } }
} })
$inventory.VirtualDirectories = @(Collect VirtualDirectories {
    $manager = New-Object Microsoft.Web.Administration.ServerManager
    try { foreach ($s in $manager.Sites) { foreach ($a in $s.Applications) { foreach ($v in $a.VirtualDirectories) { [pscustomobject]@{ Site=$s.Name; Application=$a.Path; Path=$v.Path; PhysicalPath=$v.PhysicalPath } } } } } finally { $manager.Dispose() }
})
$inventory.Certificates = @(foreach ($store in @('My','WebHosting')) { Collect "Certificates/$store" {
    if (Test-Path "Cert:\LocalMachine\$store") { Get-ChildItem "Cert:\LocalMachine\$store" | Select-Object @{n='Store';e={$store}},Subject,Issuer,Thumbprint,NotBefore,NotAfter,HasPrivateKey }
} })
$inventory.WindowsFeatures = @(Collect WindowsFeatures {
    Import-Module ServerManager
    Get-WindowsFeature | Where-Object { $_.Name -like 'Web-*' -and $_.Installed } | Select-Object Name,DisplayName,Installed
})
# Explicit allowlist: do not serialize complete configuration sections or arbitrary values.
$settings = @(
    @{Section='system.webServer/security/authentication/anonymousAuthentication'; Attributes=@('enabled')},
    @{Section='system.webServer/security/authentication/windowsAuthentication'; Attributes=@('enabled','useKernelMode','useAppPoolCredentials')},
    @{Section='system.webServer/security/authentication/basicAuthentication'; Attributes=@('enabled')},
    @{Section='system.webServer/security/authentication/digestAuthentication'; Attributes=@('enabled')},
    @{Section='system.webServer/security/access'; Attributes=@('sslFlags')},
    @{Section='system.webServer/security/requestFiltering'; Attributes=@('allowDoubleEscaping','allowHighBitCharacters')},
    @{Section='system.webServer/security/requestFiltering/requestLimits'; Attributes=@('maxAllowedContentLength','maxUrl','maxQueryString')},
    @{Section='system.webServer/directoryBrowse'; Attributes=@('enabled')},
    @{Section='system.webServer/defaultDocument'; Attributes=@('enabled')},
    @{Section='system.webServer/httpRedirect'; Attributes=@('enabled','exactDestination','httpResponseStatus')},
    @{Section='system.webServer/urlCompression'; Attributes=@('doStaticCompression','doDynamicCompression')},
    @{Section='system.webServer/httpErrors'; Attributes=@('errorMode','existingResponse')}
)
$locations = @([pscustomobject]@{Label='SERVER';Location=$null}) + @($inventory.Applications | ForEach-Object { [pscustomobject]@{Label=($_.Site+$_.Path);Location=($_.Site+$_.Path).TrimEnd('/') } })
$inventory.Settings = @(foreach ($loc in $locations) {
    foreach ($setting in $settings) { Collect "$($loc.Label)/$($setting.Section)" {
        $argsMap = @{PSPath='MACHINE/WEBROOT/APPHOST';Filter=$setting.Section;Name='.'}
        if ($loc.Location) { $argsMap.Location=$loc.Location }
        $section = Get-WebConfigurationProperty @argsMap
        foreach ($attr in $setting.Attributes) { [pscustomobject]@{ Scope=$loc.Label; Section=$setting.Section; Setting=$attr; Value=[string]$section.GetAttributeValue($attr) } }
    } }
})
$inventory.Modules = @(Collect Modules { Get-WebGlobalModule | Select-Object Name,Image,PreCondition })
# Names and selected non-secret metadata only, not arbitrary header values or rewrite actions.
$inventory.Handlers = @(foreach ($loc in $locations) { Collect "Handlers/$($loc.Label)" {
    $q=@{PSPath='MACHINE/WEBROOT/APPHOST';Filter='system.webServer/handlers/add'}; if ($loc.Location) {$q.Location=$loc.Location}
    Get-WebConfiguration @q | Select-Object @{n='Scope';e={$loc.Label}},name,path,verb,modules,resourceType,requireAccess
} })
$inventory.RulesAndHeaders = @(foreach ($loc in $locations) {
    foreach ($filter in @('system.webServer/httpProtocol/customHeaders/add','system.webServer/defaultDocument/files/add','system.webServer/rewrite/rules/rule','system.webServer/rewrite/globalRules/rule')) { Collect "$($loc.Label)/$filter" {
        $q=@{PSPath='MACHINE/WEBROOT/APPHOST';Filter=$filter}; if ($loc.Location) {$q.Location=$loc.Location}
        foreach ($item in (Get-WebConfiguration @q)) { [pscustomobject]@{Scope=$loc.Label;Section=$filter;Name=[string]$item.name;Enabled=[string]$item.enabled;DefaultDocument= $(if ($filter -like '*/defaultDocument/*') {[string]$item.value}) } }
    } }
})
$inventory.CollectionWarnings = @($warnings.ToArray() | ForEach-Object { [pscustomobject]@{Warning=$_} })
$inventory | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $root 'IIS-Inventory.json') -Encoding UTF8
$html = @('<!DOCTYPE html><html><head><meta charset="utf-8"><title>IIS Inventory</title><style>body{font:14px Segoe UI,Arial;margin:32px;color:#243447}table{border-collapse:collapse;margin-bottom:28px;width:100%}th,td{border:1px solid #ccd4dc;padding:7px;text-align:left;overflow-wrap:anywhere}th{background:#e6edf4}tr:nth-child(even){background:#f6f8fa}h2{margin-top:32px}section{overflow-x:auto}</style></head><body><h1>IIS Configuration Inventory</h1><p>Read-only configuration snapshot. Treat as sensitive infrastructure documentation.</p>')
foreach ($key in $inventory.Keys) {
    $rows = @($inventory[$key])
    $html += "<section><h2>$key ($($rows.Count))</h2>"
    if ($rows.Count -gt 0) {
        $rows | Export-Csv (Join-Path $root "$key.csv") -NoTypeInformation -Encoding UTF8
        $html += ($rows | ConvertTo-Html -Fragment | Out-String)
    } else { $html += '<p>No records collected. See collection warnings.</p>' }
    $html += '</section>'
}
$html += '</body></html>'
$html | Set-Content (Join-Path $root 'IIS-Report.html') -Encoding UTF8
@('Collection warnings:', $warnings.ToArray()) | Set-Content (Join-Path $root 'Collection-Warnings.txt') -Encoding UTF8
Write-Host "Inventory saved to $root"
Write-Host "Collection warnings: $($warnings.Count)"
