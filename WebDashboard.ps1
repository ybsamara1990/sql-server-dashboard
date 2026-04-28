# SQL Server Monitoring Web Dashboard
# This script creates a web-based dashboard for monitoring SQL servers
# Uses HttpListener for simple web server
# Real-time updates via JavaScript

param (
    [string]$CsvPath = "servers.csv",
    [int]$Port = 8080
)

# Import functions from the original script (or copy them)
# For simplicity, include them here

# Function to read server list from CSV
function Get-ServerList {
    param ([string]$Path)
    if (Test-Path $Path) {
        Import-Csv -Path $Path
    } else {
        # Default server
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
    $connString = "Server=$($ServerInfo.server);Database=$($ServerInfo.database);Connect Timeout=5;"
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
        $command.CommandTimeout = 5
        $reader = $command.ExecuteReader()
        $table = New-Object System.Data.DataTable
        $table.Load($reader)
        $connection.Close()
        Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue
        return $table
    } catch {
        $script:SqlErrorMessage = $_.Exception.Message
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

# Function to get locks and deadlocks info
function Get-LocksDeadlocks {
    param ($ConnectionString)
    $locksQuery = @"
SELECT COUNT(*) AS LockCount
FROM sys.dm_exec_requests
WHERE blocking_session_id <> 0
"@
    $locks = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $locksQuery

    $deadlocksQuery = @"
SELECT COUNT(*) AS DeadlockCount
FROM sys.dm_xe_session_targets st
INNER JOIN sys.dm_xe_sessions s ON s.address = st.event_session_address
WHERE s.name = 'system_health'
AND st.target_name = 'ring_buffer'
"@
    $deadlocks = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $deadlocksQuery

    $locksCount = if ($locks -and $locks.Rows.Count -gt 0) { $locks.Rows[0].LockCount } else { 0 }
    $deadlocksCount = if ($deadlocks -and $deadlocks.Rows.Count -gt 0) { $deadlocks.Rows[0].DeadlockCount } else { 0 }

    return @{
        Locks = $locksCount
        Deadlocks = $deadlocksCount
    }
}

# Function to get server info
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
    $ramQuery = @"
SELECT 
    total_physical_memory_kb / 1024 AS TotalRAM_MB,
    available_physical_memory_kb / 1024 AS AvailableRAM_MB,
    (total_physical_memory_kb - available_physical_memory_kb) / 1024 AS UsedRAM_MB
FROM sys.dm_os_sys_memory
"@
    $ram = Invoke-SqlQuery -ConnectionString $ConnectionString -Query $ramQuery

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

# Function to get server data
function Get-ServerData {
    param ($ServerConfig)
    $connString = Get-ConnectionString -ServerInfo $ServerConfig

    $failedJobs = Get-FailedJobs -ConnectionString $connString
    $failedJobsError = $script:SqlErrorMessage
    Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue

    $locksDeadlocks = Get-LocksDeadlocks -ConnectionString $connString
    $locksError = if ($script:SqlErrorMessage) { $script:SqlErrorMessage } else { $null }
    Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue

    $diskInfo = Get-ServerInfo -ConnectionString $connString
    $diskError = if ($script:SqlErrorMessage) { $script:SqlErrorMessage } else { $null }
    Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue

    $ramCpu = Get-RamCpu -ConnectionString $connString
    $ramError = if ($script:SqlErrorMessage) { $script:SqlErrorMessage } else { $null }
    Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue

    $replStatus = Get-ReplicationStatus -ConnectionString $connString
    $replError = if ($script:SqlErrorMessage) { $script:SqlErrorMessage } else { $null }
    Remove-Variable -Name SqlErrorMessage -Scope Script -ErrorAction SilentlyContinue

    $sqlError = $failedJobsError
    if (-not $sqlError) { $sqlError = $locksError }
    if (-not $sqlError) { $sqlError = $diskError }
    if (-not $sqlError) { $sqlError = $ramError }
    if (-not $sqlError) { $sqlError = $replError }

    if ($sqlError -and $sqlError -isnot [string]) {
        $sqlError = $sqlError.ToString()
    }

    $failedJobsOut = @()
    if ($failedJobs -is [System.Data.DataTable] -and $failedJobs.Rows -ne $null -and $failedJobs.Rows.Count -gt 0) {
        foreach ($row in $failedJobs.Rows) {
            $failedJobsOut += [PSCustomObject]@{
                JobName = $row["JobName"]
                run_date = $row["run_date"]
                run_time = $row["run_time"]
                message = $row["message"]
            }
        }
    }

    $serverInfoOut = @()
    if ($diskInfo -is [System.Data.DataTable] -and $diskInfo.Rows -ne $null -and $diskInfo.Rows.Count -gt 0) {
        foreach ($row in $diskInfo.Rows) {
            $serverInfoOut += [PSCustomObject]@{
                Drive = $row["Drive"]
                TotalGB = $row["TotalGB"]
                AvailableGB = $row["AvailableGB"]
                UsedGB = $row["UsedGB"]
            }
        }
    }

    $replOut = @()
    if ($replStatus -is [System.Data.DataTable] -and $replStatus.Rows -ne $null -and $replStatus.Rows.Count -gt 0) {
        foreach ($row in $replStatus.Rows) {
            $replOut += [PSCustomObject]@{
                PublicationName = $row["PublicationName"]
                SubscriberDB = $row["SubscriberDB"]
                Status = $row["Status"]
                LastSyncStatus = $row["LastSyncStatus"]
                LastSyncSummary = $row["LastSyncSummary"]
            }
        }
    }

    $serverName = ''
    $serverHost = ''
    if ($ServerConfig) {
        if ($ServerConfig.PSObject.Properties.Match('name')) {
            $serverName = $ServerConfig.PSObject.Properties['name'].Value
        }
        if ($ServerConfig.PSObject.Properties.Match('server')) {
            $serverHost = $ServerConfig.PSObject.Properties['server'].Value
        }
    }

    return @{
        Server = "$serverName ($serverHost)"
        SqlError = $sqlError
        FailedJobs = $failedJobsOut
        Locks = $locksDeadlocks.Locks
        Deadlocks = $locksDeadlocks.Deadlocks
        ServerInfo = $serverInfoOut
        RAM = if ($ramCpu.RAM) {
            @{
                Total = $ramCpu.RAM.TotalRAM_MB
                Used = $ramCpu.RAM.UsedRAM_MB
                Available = $ramCpu.RAM.AvailableRAM_MB
            }
        } else {
            @{}
        }
        CPU = $ramCpu.CPU
        Replication = $replOut
    }
}

# Load servers
$servers = Get-ServerList -Path $CsvPath

# HTML templates
$indexHtml = @"
<!DOCTYPE html>
<html>
<head>
    <title>SQL Server Dashboard</title>
    <style>
        body { font-family: Arial; margin: 20px; }
        ul { list-style: none; }
        li { margin: 10px 0; }
        a { text-decoration: none; color: blue; }
    </style>
</head>
<body>
    <h1>SQL Server Monitoring Dashboard</h1>
    <h2>Servers</h2>
    <ul>
        $(foreach ($server in $servers) {
            "<li><a href='/server/$($server.id)'>$($server.name) - $($server.server)</a></li>"
        })
    </ul>
</body>
</html>
"@

$serverHtml = @"
<!DOCTYPE html>
<html>
<head>
    <title>Server Details</title>
    <style>
        body { font-family: Arial; margin: 20px; }
        .section { margin: 20px 0; }
        pre { background: #f4f4f4; padding: 10px; }
    </style>
</head>
<body>
    <h1 id="serverTitle">Loading...</h1>
    <button onclick="location.href='/'">Back to Servers</button>
    <button onclick="refreshData()">Refresh</button>
    
    <div class="section">
        <h2>SQL Status</h2>
        <pre id="sqlError">Loading...</pre>
    </div>
    <div class="section">
        <h2>Failed Jobs</h2>
        <pre id="failedJobs">Loading...</pre>
    </div>
    
    <div class="section">
        <h2>Locks and Deadlocks</h2>
        <p>Current Locks: <span id="locks">0</span></p>
        <p>Deadlocks: <span id="deadlocks">0</span></p>
    </div>
    
    <div class="section">
        <h2>Server Info (Disks)</h2>
        <pre id="serverInfo">Loading...</pre>
    </div>
    
    <div class="section">
        <h2>RAM and CPU</h2>
        <div id="ramCpu">Loading...</div>
    </div>
    
    <div class="section">
        <h2>Replication Status</h2>
        <pre id="replication">Loading...</pre>
    </div>
    
    <script>
        let serverId = window.location.pathname.split('/')[2];
        
        function refreshData() {
            fetch('/api/server/' + serverId)
                .then(response => response.json())
                .then(data => {
                    document.getElementById('serverTitle').textContent = data.Server || 'Server';
                    const failedJobs = Array.isArray(data.FailedJobs) ? data.FailedJobs : [];
                    document.getElementById('failedJobs').textContent = failedJobs.length
                        ? failedJobs.map(j => `${j.JobName} - ${j.run_date} ${j.run_time}: ${j.message}`).join('\n')
                        : 'No failed jobs';
                    document.getElementById('locks').textContent = data.Locks;
                    document.getElementById('deadlocks').textContent = data.Deadlocks;
                    const sqlError = data.SqlError || '';
                    document.getElementById('sqlError').textContent = sqlError
                        ? `SQL Error: ${sqlError}`
                        : 'Connected';
                    const serverInfo = Array.isArray(data.ServerInfo) ? data.ServerInfo : [];
                    document.getElementById('serverInfo').textContent = serverInfo.length
                        ? serverInfo.map(d => `${d.Drive}: Total ${d.TotalGB}GB, Used ${d.UsedGB}GB, Available ${d.AvailableGB}GB`).join('\n')
                        : 'No data';
                    const ram = data.RAM || {};
                    document.getElementById('ramCpu').innerHTML = `RAM: Total ${ram.Total || 0} MB, Used ${ram.Used || 0} MB, Available ${ram.Available || 0} MB<br>CPU Utilization: ${data.CPU}%`;
                    const replication = Array.isArray(data.Replication) ? data.Replication : [];
                    document.getElementById('replication').textContent = replication.length
                        ? replication.map(r => `${r.PublicationName} - ${r.SubscriberDB}: ${r.Status}`).join('\n')
                        : 'No replication';
                })
                .catch(err => {
                    console.error('Error:', err);
                    document.getElementById('sqlError').textContent = `Fetch error: ${err}`;
                    document.getElementById('failedJobs').textContent = 'Error loading failed jobs';
                    document.getElementById('serverInfo').textContent = 'Error loading server info';
                    document.getElementById('ramCpu').textContent = 'Error loading RAM/CPU';
                    document.getElementById('replication').textContent = 'Error loading replication';
                });
        }
        
        refreshData();
        setInterval(refreshData, 30000); // Refresh every 30 seconds
    </script>
</body>
</html>
"@

function Get-FreePort {
    param(
        [int]$StartPort = 8080,
        [int]$EndPort = 8090
    )
    for ($p = $StartPort; $p -le $EndPort; $p++) {
        try {
            $temp = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $p)
            $temp.Start()
            $temp.Stop()
            return $p
        } catch {
            continue
        }
    }
    return $null
}

# Start web server
$AvailablePort = Get-FreePort -StartPort $Port -EndPort ($Port + 10)
if (-not $AvailablePort) {
    Throw "No free port found between $Port and $($Port + 10). Please specify another port."
}
$Port = $AvailablePort
$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add("http://localhost:$Port/")
try {
    $listener.Start()
} catch {
    Throw "Failed to start web listener on http://localhost:$Port/ - $_"
}
Write-Host "Web dashboard running at http://localhost:$Port/"

try {
    while ($listener.IsListening) {
        $context = $listener.GetContext()
        $request = $context.Request
        $response = $context.Response
        
        $url = $request.Url.AbsolutePath
        
        if ($url -eq "/") {
            $content = $indexHtml
            $response.ContentType = "text/html"
        } elseif ($url -match "^/server/(\d+)$") {
            $id = $matches[1]
            $server = $servers | Where-Object { $_.id -eq $id }
            if ($server) {
                $content = $serverHtml
                $response.ContentType = "text/html"
            } else {
                $content = "<h1>Server not found</h1>"
                $response.ContentType = "text/html"
            }
        } elseif ($url -match "^/api/server/(\d+)$") {
            $id = $matches[1]
            $server = $servers | Where-Object { $_.id -eq $id }
            if ($server) {
                $data = Get-ServerData $server
                $content = $data | ConvertTo-Json
                $response.ContentType = "application/json"
            } else {
                $response.StatusCode = 404
                $content = '{"error": "Server not found"}'
            }
        } else {
            $response.StatusCode = 404
            $content = "<h1>404 Not Found</h1>"
            $response.ContentType = "text/html"
        }
        
        $buffer = [System.Text.Encoding]::UTF8.GetBytes($content)
        $response.ContentLength64 = $buffer.Length
        $response.OutputStream.Write($buffer, 0, $buffer.Length)
        $response.OutputStream.Close()
    }
} finally {
    if ($listener -and $listener.IsListening) {
        $listener.Stop()
    }
}