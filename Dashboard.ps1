# SQL Server Monitoring Dashboard
# This script creates a PowerShell GUI dashboard to monitor SQL servers
# Features: Failed jobs, deadlocks/locks, server info (disks, RAM, CPU), replication status
# Real-time updates, server selection

param (
    [string]$CsvPath = "servers.csv"  # Path to CSV file with server details
)

# Load required assemblies
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

# Function to read server list from CSV
function Get-ServerList {
    param ([string]$Path)
    if (Test-Path $Path) {
        Import-Csv -Path $Path
    } else {
        # Default server if no CSV
        [PSCustomObject]@{
            id = 1
            name = "Primary SQL"
            server = "192.168.1.131"
            database = "master"
            uid = "sa"
            pwd = "Pass@word1"
            trust_server_certificate = "yes"
        }
    }
}

# Function to create SQL connection string
function Get-ConnectionString {
    param ($ServerInfo)
    $connString = "Server=$($ServerInfo.server);Database=$($ServerInfo.database);"
    if ($ServerInfo.trust_server_certificate -eq "yes") {
        $connString += "TrustServerCertificate=True;"
    }
    if ($ServerInfo.uid -and $ServerInfo.pwd) {
        $connString += "User Id=$($ServerInfo.uid);Password=$($ServerInfo.pwd);"
    } else {
        $connString += "Integrated Security=True;"
    }
    return $connString
}

# Function to execute SQL query
function Invoke-SqlQuery {
    param ($ConnectionString, $Query)
    try {
        $connection = New-Object System.Data.SqlClient.SqlConnection
        $connection.ConnectionString = $ConnectionString
        $connection.Open()
        $command = $connection.CreateCommand()
        $command.CommandText = $Query
        $reader = $command.ExecuteReader()
        $table = New-Object System.Data.DataTable
        $table.Load($reader)
        $connection.Close()
        return $table
    } catch {
        Write-Warning "Error executing query: $($_.Exception.Message)"
        return $null
    }
}

# Function to get failed jobs
function Get-FailedJobs {
    param ($ConnectionString)
    $query = @"
SELECT TOP 10 j.name AS JobName, h.run_date, h.run_time, h.message
FROM msdb.dbo.sysjobs j
INNER JOIN msdb.dbo.sysjobhistory h ON j.job_id = h.job_id
WHERE h.run_status = 0
ORDER BY h.run_date DESC, h.run_time DESC
"@
    return Invoke-SqlQuery -ConnectionString $ConnectionString -Query $query
}

# Function to get locks, blocking sessions, and deadlocks info
function Get-LocksDeadlocks {
    param ($ConnectionString)
    # Blocking sessions detail
    $blockingQuery = @"
SELECT
    r.session_id AS SessionId,
    r.blocking_session_id AS BlockedBy,
    r.wait_type AS WaitType,
    r.wait_time / 1000 AS WaitSec,
    DB_NAME(r.database_id) AS DatabaseName,
    s.login_name AS LoginName,
    s.host_name AS HostName,
    LEFT(t.text, 120) AS QueryText
FROM sys.dm_exec_requests r
INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE r.blocking_session_id <> 0
ORDER BY r.wait_time DESC
"@
    $blocking = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $blockingQuery

    # Real deadlock count from system_health ring buffer XML
    $deadlocksQuery = @"
;WITH SystemHealth AS (
    SELECT CAST(st.target_data AS XML) AS TargetData
    FROM sys.dm_xe_session_targets st
    INNER JOIN sys.dm_xe_sessions s ON s.address = st.event_session_address
    WHERE s.name = 'system_health' AND st.target_name = 'ring_buffer'
)
SELECT
    TargetData.value('count(/RingBufferTarget/event[@name="xml_deadlock_report"])', 'int') AS DeadlockCount,
    TargetData.value('(/RingBufferTarget/event[@name="xml_deadlock_report"][last()]/@timestamp)[1]', 'datetime') AS LastDeadlockUtc
FROM SystemHealth
"@
    $deadlocks = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $deadlocksQuery

    $locksCount = if ($blocking) { $blocking.Rows.Count } else { 0 }
    $deadlocksCount = if ($deadlocks -and $deadlocks.Rows.Count -gt 0) { $deadlocks.Rows[0].DeadlockCount } else { 0 }
    $lastDeadlock = if ($deadlocks -and $deadlocks.Rows.Count -gt 0 -and $deadlocks.Rows[0].LastDeadlockUtc -isnot [System.DBNull]) {
        $deadlocks.Rows[0].LastDeadlockUtc
    } else { $null }

    return @{
        Locks = $locksCount
        Deadlocks = $deadlocksCount
        LastDeadlock = $lastDeadlock
        BlockingDetail = $blocking
    }
}

# Function to get server info (disks, spaces)
function Get-ServerInfo {
    param ($ConnectionString)
    $query = @"
SELECT 
    vs.volume_mount_point AS Drive,
    vs.total_bytes / 1024 / 1024 / 1024 AS TotalGB,
    vs.available_bytes / 1024 / 1024 / 1024 AS AvailableGB,
    (vs.total_bytes - vs.available_bytes) / 1024 / 1024 / 1024 AS UsedGB
FROM sys.master_files mf
CROSS APPLY sys.dm_os_volume_stats(mf.database_id, mf.file_id) vs
GROUP BY vs.volume_mount_point, vs.total_bytes, vs.available_bytes
"@
    return Invoke-SqlQuery -ConnectionString $ConnectionString -Query $query
}

# Function to get RAM and CPU
function Get-RamCpu {
    param ($ConnectionString)
    # RAM
    $ramQuery = @"
SELECT 
    total_physical_memory_kb / 1024 AS TotalRAM_MB,
    available_physical_memory_kb / 1024 AS AvailableRAM_MB,
    (total_physical_memory_kb - available_physical_memory_kb) / 1024 AS UsedRAM_MB
FROM sys.dm_os_sys_memory
"@
    $ram = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $ramQuery

    # CPU (simplified, using ring buffer)
    $cpuQuery = @"
SELECT TOP 1
    record.value('(./Record/@id)[1]', 'int') AS record_id,
    record.value('(./Record/SchedulerMonitorEvent/SystemHealth/ProcessUtilization)[1]', 'int') AS CPU_Utilization
FROM (
    SELECT [timestamp], convert(xml, record) AS record
    FROM sys.dm_os_ring_buffers
    WHERE ring_buffer_type = N'RING_BUFFER_SCHEDULER_MONITOR'
    AND record LIKE '%<SystemHealth>%'
) AS x
ORDER BY [timestamp] DESC
"@
    $cpu = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $cpuQuery

    $ramData = if ($ram -and $ram.Rows.Count -gt 0) { $ram.Rows[0] } else { $null }
    $cpuUtil = if ($cpu -and $cpu.Rows.Count -gt 0) { $cpu.Rows[0].CPU_Utilization } else { 0 }

    return @{
        RAM = $ramData
        CPU = $cpuUtil
    }
}

# Function to get replication status
function Get-ReplicationStatus {
    param ($ConnectionString)
    $query = @"
SELECT 
    p.publication AS PublicationName,
    s.subscriber_db AS SubscriberDB,
    s.status AS Status,
    s.last_sync_status AS LastSyncStatus,
    s.last_sync_summary AS LastSyncSummary
FROM distribution.dbo.MSpublications p
LEFT JOIN distribution.dbo.MSsubscriptions s ON p.publication_id = s.publication_id
"@
    return Invoke-SqlQuery -ConnectionString $ConnectionString -Query $query
}

# Function to get backup status per database
function Get-BackupStatus {
    param ($ConnectionString)
    $query = @"
SELECT
    d.name AS DatabaseName,
    d.recovery_model_desc AS RecoveryModel,
    MAX(CASE WHEN bs.type = 'D' THEN bs.backup_finish_date END) AS LastFullBackup,
    MAX(CASE WHEN bs.type = 'I' THEN bs.backup_finish_date END) AS LastDiffBackup,
    MAX(CASE WHEN bs.type = 'L' THEN bs.backup_finish_date END) AS LastLogBackup,
    DATEDIFF(HOUR, MAX(CASE WHEN bs.type = 'D' THEN bs.backup_finish_date END), GETDATE()) AS HrsSinceFull
FROM sys.databases d
LEFT JOIN msdb.dbo.backupset bs ON bs.database_name = d.name
WHERE d.database_id > 4 AND d.state_desc = 'ONLINE'
GROUP BY d.name, d.recovery_model_desc
ORDER BY HrsSinceFull DESC, d.name
"@
    return Invoke-SqlQuery -ConnectionString $ConnectionString -Query $query
}

# Quick connectivity probe — returns @{ Ok=$true } or @{ Ok=$false; Error=<message> }
function Test-SqlConnection {
    param ($ConnectionString)
    try {
        $connection = New-Object System.Data.SqlClient.SqlConnection
        $connection.ConnectionString = $ConnectionString
        $connection.Open()
        $connection.Close()
        return @{ Ok = $true }
    } catch {
        return @{ Ok = $false; Error = $_.Exception.Message }
    }
}

# Function to refresh data for a server
function Refresh-ServerData {
    param ($ServerInfo, $Form)
    $connString = Get-ConnectionString -ServerInfo $ServerInfo

    # Update labels
    $Form.Controls["lblServer"].Text = "Server: $($ServerInfo.name) ($($ServerInfo.server))"

    # Connectivity check first — if the server is unreachable, skip the rest and surface the error on every panel
    $probe = Test-SqlConnection -ConnectionString $connString
    if (-not $probe.Ok) {
        $shortErr = ($probe.Error -split "`r?`n")[0]
        $detail = "UNREACHABLE - $($ServerInfo.server)`r`n`r`nConnection string: $connString`r`n`r`nError: $($probe.Error)"
        foreach ($name in 'txtFailedJobs','txtLocks','txtServerInfo','txtRamCpu','txtReplication','txtBackup') {
            if ($Form.Controls[$name]) { $Form.Controls[$name].Text = $detail }
        }
        $Form.Controls["lblStatus"].Text = "[$(Get-Date -Format 'HH:mm:ss')]  UNREACHABLE: $shortErr"
        $Form.Controls["lblStatus"].ForeColor = [System.Drawing.Color]::Red
        return
    }

    # Failed Jobs — highlight in red if there are any
    $failedJobs = Get-FailedJobs -ConnectionString $connString
    if ($failedJobs -and $failedJobs.Rows.Count -gt 0) {
        $Form.Controls["txtFailedJobs"].Text = ($failedJobs | Select-Object JobName, run_date, run_time, message | Format-Table -AutoSize | Out-String).Trim()
        $Form.Controls["txtFailedJobs"].BackColor = [System.Drawing.Color]::MistyRose
    } else {
        $Form.Controls["txtFailedJobs"].Text = "No failed jobs."
        $Form.Controls["txtFailedJobs"].BackColor = [System.Drawing.Color]::White
    }

    # Locks, blocking, and deadlocks
    $locksDeadlocks = Get-LocksDeadlocks -ConnectionString $connString
    $summary = "Blocking sessions: $($locksDeadlocks.Locks)   Deadlocks (system_health): $($locksDeadlocks.Deadlocks)"
    if ($locksDeadlocks.LastDeadlock) {
        $summary += "   Last deadlock (UTC): $($locksDeadlocks.LastDeadlock)"
    }
    if ($locksDeadlocks.BlockingDetail -and $locksDeadlocks.BlockingDetail.Rows.Count -gt 0) {
        $detail = ($locksDeadlocks.BlockingDetail | Format-Table -AutoSize | Out-String).Trim()
        $Form.Controls["txtLocks"].Text = "$summary`r`n`r`n$detail"
        $Form.Controls["txtLocks"].BackColor = [System.Drawing.Color]::LightYellow
    } else {
        $Form.Controls["txtLocks"].Text = $summary
        $Form.Controls["txtLocks"].BackColor = [System.Drawing.Color]::White
    }

    # Server Info
    $serverInfo = Get-ServerInfo -ConnectionString $connString
    $Form.Controls["txtServerInfo"].Text = if ($serverInfo) {
        ($serverInfo | Format-Table -AutoSize | Out-String).Trim()
    } else { "Error retrieving server info." }

    # RAM and CPU
    $ramCpu = Get-RamCpu -ConnectionString $connString
    $Form.Controls["txtRamCpu"].Text = if ($ramCpu.RAM) {
        "RAM: Total $($ramCpu.RAM.TotalRAM_MB) MB, Used $($ramCpu.RAM.UsedRAM_MB) MB, Available $($ramCpu.RAM.AvailableRAM_MB) MB`r`nCPU Utilization: $($ramCpu.CPU)%"
    } else { "Error retrieving RAM/CPU data." }

    # Replication Status
    $replStatus = Get-ReplicationStatus -ConnectionString $connString
    $Form.Controls["txtReplication"].Text = if ($replStatus -and $replStatus.Rows.Count -gt 0) {
        ($replStatus | Format-Table -AutoSize | Out-String).Trim()
    } else { "No replication configured or error retrieving data." }

    # Backup Status — flag DBs with no full backup or full backup older than 24h
    $backupStatus = Get-BackupStatus -ConnectionString $connString
    if ($backupStatus -and $backupStatus.Rows.Count -gt 0) {
        $Form.Controls["txtBackup"].Text = ($backupStatus | Format-Table -AutoSize | Out-String).Trim()
        $stale = $backupStatus | Where-Object { $_.HrsSinceFull -is [System.DBNull] -or $_.HrsSinceFull -gt 24 }
        $Form.Controls["txtBackup"].BackColor = if ($stale) { [System.Drawing.Color]::MistyRose } else { [System.Drawing.Color]::White }
    } else {
        $Form.Controls["txtBackup"].Text = "No user databases or error retrieving backup data."
        $Form.Controls["txtBackup"].BackColor = [System.Drawing.Color]::White
    }

    # Status bar
    $Form.Controls["lblStatus"].Text = "[$(Get-Date -Format 'HH:mm:ss')]  Connected to $($ServerInfo.server) - refresh OK"
    $Form.Controls["lblStatus"].ForeColor = [System.Drawing.Color]::DarkGreen
}

# Main GUI
$servers = Get-ServerList -Path $CsvPath

$form = New-Object System.Windows.Forms.Form
$form.Text = "SQL Server Monitoring Dashboard"
$form.Size = New-Object System.Drawing.Size(1200, 900)
$form.StartPosition = "CenterScreen"
$form.Font = New-Object System.Drawing.Font("Consolas", 9)

# Server List
$lblServers = New-Object System.Windows.Forms.Label
$lblServers.Text = "Servers:"
$lblServers.Location = New-Object System.Drawing.Point(10, 10)
$form.Controls.Add($lblServers)

$listServers = New-Object System.Windows.Forms.ListBox
$listServers.Location = New-Object System.Drawing.Point(10, 30)
$listServers.Size = New-Object System.Drawing.Size(200, 300)
foreach ($server in $servers) {
    $listServers.Items.Add("$($server.name) - $($server.server)")
}
$form.Controls.Add($listServers)

# Details Panel
$lblServer = New-Object System.Windows.Forms.Label
$lblServer.Text = "Select a server"
$lblServer.Location = New-Object System.Drawing.Point(220, 10)
$lblServer.Size = New-Object System.Drawing.Size(950, 20)
$lblServer.Name = "lblServer"
$form.Controls.Add($lblServer)

# Failed Jobs
$lblFailedJobs = New-Object System.Windows.Forms.Label
$lblFailedJobs.Text = "Failed Jobs:"
$lblFailedJobs.Location = New-Object System.Drawing.Point(220, 40)
$form.Controls.Add($lblFailedJobs)

$txtFailedJobs = New-Object System.Windows.Forms.TextBox
$txtFailedJobs.Multiline = $true
$txtFailedJobs.ScrollBars = "Vertical"
$txtFailedJobs.Location = New-Object System.Drawing.Point(220, 60)
$txtFailedJobs.Size = New-Object System.Drawing.Size(950, 100)
$txtFailedJobs.Name = "txtFailedJobs"
$form.Controls.Add($txtFailedJobs)

# Locks
$lblLocks = New-Object System.Windows.Forms.Label
$lblLocks.Text = "Locks and Deadlocks:"
$lblLocks.Location = New-Object System.Drawing.Point(220, 170)
$form.Controls.Add($lblLocks)

$txtLocks = New-Object System.Windows.Forms.TextBox
$txtLocks.Multiline = $true
$txtLocks.Location = New-Object System.Drawing.Point(220, 190)
$txtLocks.Size = New-Object System.Drawing.Size(950, 50)
$txtLocks.Name = "txtLocks"
$form.Controls.Add($txtLocks)

# Server Info
$lblServerInfo = New-Object System.Windows.Forms.Label
$lblServerInfo.Text = "Server Info (Disks/Spaces):"
$lblServerInfo.Location = New-Object System.Drawing.Point(220, 250)
$form.Controls.Add($lblServerInfo)

$txtServerInfo = New-Object System.Windows.Forms.TextBox
$txtServerInfo.Multiline = $true
$txtServerInfo.ScrollBars = "Vertical"
$txtServerInfo.Location = New-Object System.Drawing.Point(220, 270)
$txtServerInfo.Size = New-Object System.Drawing.Size(950, 100)
$txtServerInfo.Name = "txtServerInfo"
$form.Controls.Add($txtServerInfo)

# RAM/CPU
$lblRamCpu = New-Object System.Windows.Forms.Label
$lblRamCpu.Text = "RAM and CPU:"
$lblRamCpu.Location = New-Object System.Drawing.Point(220, 380)
$form.Controls.Add($lblRamCpu)

$txtRamCpu = New-Object System.Windows.Forms.TextBox
$txtRamCpu.Multiline = $true
$txtRamCpu.Location = New-Object System.Drawing.Point(220, 400)
$txtRamCpu.Size = New-Object System.Drawing.Size(950, 50)
$txtRamCpu.Name = "txtRamCpu"
$form.Controls.Add($txtRamCpu)

# Replication
$lblReplication = New-Object System.Windows.Forms.Label
$lblReplication.Text = "Replication Status:"
$lblReplication.Location = New-Object System.Drawing.Point(220, 460)
$form.Controls.Add($lblReplication)

$txtReplication = New-Object System.Windows.Forms.TextBox
$txtReplication.Multiline = $true
$txtReplication.ScrollBars = "Vertical"
$txtReplication.Location = New-Object System.Drawing.Point(220, 480)
$txtReplication.Size = New-Object System.Drawing.Size(950, 100)
$txtReplication.Name = "txtReplication"
$form.Controls.Add($txtReplication)

# Backup Status
$lblBackup = New-Object System.Windows.Forms.Label
$lblBackup.Text = "Backup Status (user DBs):"
$lblBackup.Location = New-Object System.Drawing.Point(220, 590)
$lblBackup.Size = New-Object System.Drawing.Size(300, 20)
$form.Controls.Add($lblBackup)

$txtBackup = New-Object System.Windows.Forms.TextBox
$txtBackup.Multiline = $true
$txtBackup.ScrollBars = "Vertical"
$txtBackup.Location = New-Object System.Drawing.Point(220, 610)
$txtBackup.Size = New-Object System.Drawing.Size(950, 130)
$txtBackup.Name = "txtBackup"
$txtBackup.ReadOnly = $true
$form.Controls.Add($txtBackup)

# Refresh Button
$btnRefresh = New-Object System.Windows.Forms.Button
$btnRefresh.Text = "Refresh"
$btnRefresh.Location = New-Object System.Drawing.Point(10, 340)
$btnRefresh.Size = New-Object System.Drawing.Size(200, 30)
$form.Controls.Add($btnRefresh)

# Auto-refresh toggle
$chkAutoRefresh = New-Object System.Windows.Forms.CheckBox
$chkAutoRefresh.Text = "Auto-refresh every"
$chkAutoRefresh.Location = New-Object System.Drawing.Point(10, 380)
$chkAutoRefresh.Size = New-Object System.Drawing.Size(130, 24)
$chkAutoRefresh.Checked = $true
$form.Controls.Add($chkAutoRefresh)

$numInterval = New-Object System.Windows.Forms.NumericUpDown
$numInterval.Location = New-Object System.Drawing.Point(140, 380)
$numInterval.Size = New-Object System.Drawing.Size(45, 24)
$numInterval.Minimum = 5
$numInterval.Maximum = 600
$numInterval.Value = 30
$form.Controls.Add($numInterval)

$lblSec = New-Object System.Windows.Forms.Label
$lblSec.Text = "sec"
$lblSec.Location = New-Object System.Drawing.Point(188, 384)
$lblSec.Size = New-Object System.Drawing.Size(30, 20)
$form.Controls.Add($lblSec)

# Status bar
$lblStatus = New-Object System.Windows.Forms.Label
$lblStatus.Text = "Idle - select a server to begin."
$lblStatus.Location = New-Object System.Drawing.Point(10, 760)
$lblStatus.Size = New-Object System.Drawing.Size(1160, 22)
$lblStatus.BorderStyle = [System.Windows.Forms.BorderStyle]::Fixed3D
$lblStatus.Name = "lblStatus"
$lblStatus.TextAlign = [System.Drawing.ContentAlignment]::MiddleLeft
$form.Controls.Add($lblStatus)

# Timer for real-time updates
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = [int]$numInterval.Value * 1000
$timer.Add_Tick({
    if ($listServers.SelectedIndex -ge 0) {
        $selectedServer = $servers[$listServers.SelectedIndex]
        Refresh-ServerData -ServerInfo $selectedServer -Form $form
    }
})

# Event handlers
$listServers.Add_SelectedIndexChanged({
    $selectedIndex = $listServers.SelectedIndex
    if ($selectedIndex -ge 0) {
        $selectedServer = $servers[$selectedIndex]
        Refresh-ServerData -ServerInfo $selectedServer -Form $form
        if ($chkAutoRefresh.Checked) { $timer.Start() }
    } else {
        $timer.Stop()
    }
})

$btnRefresh.Add_Click({
    if ($listServers.SelectedIndex -ge 0) {
        $selectedServer = $servers[$listServers.SelectedIndex]
        Refresh-ServerData -ServerInfo $selectedServer -Form $form
    }
})

$chkAutoRefresh.Add_CheckedChanged({
    if ($chkAutoRefresh.Checked -and $listServers.SelectedIndex -ge 0) {
        $timer.Start()
    } else {
        $timer.Stop()
    }
})

$numInterval.Add_ValueChanged({
    $wasRunning = $timer.Enabled
    $timer.Stop()
    $timer.Interval = [int]$numInterval.Value * 1000
    if ($wasRunning) { $timer.Start() }
})

# Show form
$form.ShowDialog()