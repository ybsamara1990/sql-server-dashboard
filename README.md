# SQL Server Monitoring Dashboard

This project provides two versions of a dashboard for monitoring SQL servers: a Windows Forms GUI and a web-based interface.

## Features

- **Server List**: Displays all servers from the CSV file.
- **Real-time Monitoring**: Refreshes data every 30 seconds when viewing a server.
- **Metrics**:
  - Failed SQL Agent jobs
  - Current lock count and deadlock statistics
  - Disk drive information with space usage
  - RAM utilization (total, used, available)
  - CPU utilization percentage
  - Replication status (publications and subscriptions)

## Requirements

- PowerShell 5.1 or higher
- Access to SQL servers (credentials in CSV)

## Usage

### Windows Forms Version (Dashboard.ps1)

1. Run the script: `.\Dashboard.ps1`
2. Select a server from the list to view its monitoring data
3. Data refreshes automatically, or click "Refresh" manually

### Web Version (WebDashboard.ps1)

1. Run the script: `.\WebDashboard.ps1`
2. Open a web browser and go to `http://localhost:8080`
3. Click on a server to view its details
4. Data refreshes automatically every 30 seconds

## Python Web Version (PyDashboard.py)

1. Install Python 3.9+ and required packages:
   ```powershell
   python -m pip install -r requirements.txt
   ```
2. Run the script:
   ```powershell
   python .\PyDashboard.py
   ```
3. Open a browser and go to `http://localhost:5000`

## CSV File

Prepare a CSV file named `servers.csv` with columns: `id,name,server,database,uid,pwd,trust_server_certificate`

- `trust_server_certificate`: "yes" or "no"
- If uid/pwd empty, uses Windows authentication

## Sample CSV

```
id,name,server,database,uid,pwd,trust_server_certificate
1,Primary SQL,192.168.1.131,master,sa,Pass@word1,yes
```

## Notes

- Deadlock detection is simplified; may require extended events for accurate counts.
- Replication queries assume a distributor database is present.
- Ensure SQL Server permissions allow querying system views and DMVs.