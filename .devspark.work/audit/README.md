# IIS inventory collection

Get-IISInventory.ps1 captures a read-only IIS configuration snapshot for reconciling web properties with GitHub and Cloudflare.

The VM owner runs it in Windows PowerShell 5.1 as Administrator:

    .\.devspark.work\audit\Get-IISInventory.ps1 -OutputPath C:\IISInventory

It creates timestamped JSON, CSV and HTML reports. Collection uses an explicit settings allowlist; it records certificate metadata and names without exporting private keys, credentials or arbitrary configuration values.

The resulting inventory is sensitive infrastructure data. Keep it outside this repository and map it into the dashboard's private web-property inventory using the management handoff. This directory contains the reusable collector, not a live server export.
