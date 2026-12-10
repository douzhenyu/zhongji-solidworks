# CIMC SolidWorks 提取服务

上传包含 `.SLDDRW`、`.SLDASM` 和 `.SLDPRT` 的工程 ZIP，服务逐张启动 CIMC 提取工具，并将每张成功图纸的 `_api.json`、`_spatial.json` 和 `_api.pdf` 打包。ZIP 里的 CAD 目录关系应与原工程一致。服务按任务串行访问 SolidWorks，六种 CIMC 图号自动使用各自的空间分析规则，其他图号沿用提取工具的默认模式。

## 在 Windows 虚拟机启动

1. 将整套部署包解压到单独目录，建议使用短路径，例如 `D:\CIMC-CAD`。
2. 使用能正常打开 SolidWorks 工程图的交互式 Windows 账号登录。需要激活的 SolidWorks 2023 SP2.1 或经验证的兼容版本，以及 Python 3.12 或更高版本。服务使用 Python 标准库。
3. 为 CIMC 使用独立的 SolidWorks 桌面会话或虚拟机，避免多个服务同时使用同一个桌面会话里的 SolidWorks。保持该 Windows 账号登录。
4. 在解压目录的 PowerShell 中执行下列命令。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Verify-Package.ps1
[type]::GetTypeFromProgID('SldWorks.Application', $true).GUID
python .\cimc_cad_api.py --host 0.0.0.0 --port 8767
```

第二行应输出当前安装在 64 位 PowerShell 中注册的 SolidWorks COM 类 ID。如果查询失败，先用运行服务的账号确认 SolidWorks 已安装、激活并可打开工程图，再检查该安装的 COM 注册。

若使用内网 HTTPS 反向代理，启动时可绑定 `127.0.0.1`，将代理转发至虚拟机的 `8767`。若从其他主机直连，按虚拟机的防火墙和网络策略放行 TCP 8767 给调用端。代理需要支持 500 MiB ZIP 请求和明确的 `Content-Length`。

任务输入、解包工作目录、提取日志和结果默认保存在 `output\jobs`，可用 `--data-dir` 指定独立数据目录。任务产物保留在磁盘上，由部署方定期清理已结束的任务目录。

## 接口

接口可直接调用。提交成功后保留任务 ID，继续轮询，重复上传会创建新任务。

| 方法和路径 | 响应 |
| --- | --- |
| `GET /api/v1/health` | HTTP 200，报告 API 进程在线 |
| `POST /api/v1/jobs` | 请求体为 ZIP 原始二进制，`Content-Type: application/zip`，最大 500 MiB。成功返回 HTTP 202、`id` 和 `statusUrl` |
| `GET /api/v1/jobs/{id}` | 返回任务状态、进度、逐图状态、错误和 `downloadUrl` |
| `GET /api/v1/jobs/{id}/bundle` | 下载 ZIP。任务需达到 `completed` 或 `partial`，否则返回 HTTP 409 |

运行状态为 `queued`、`extracting`、`converting`。终态为 `completed`、`partial`、`failed`。成功和部分成功时，结果 ZIP 包含 `manifest.json` 和每张成功图纸的三件套。逐图原始提取日志保存在任务目录下，按处理顺序编号。重启会将中断的任务标为失败，可以重新提交。

## 验收调用

```powershell
$base = 'http://127.0.0.1:8767'
Invoke-RestMethod -Uri "$base/api/v1/health"
$job = Invoke-RestMethod -Method Post -Uri "$base/api/v1/jobs" `
    -ContentType 'application/zip' -InFile '.\汉德测试.zip'
$status = Invoke-RestMethod -Uri ($base + $job.statusUrl)
$status
# 重复查询，直到到达终态。completed 或 partial 时下载。
Invoke-WebRequest -Uri ($base + $status.downloadUrl) -OutFile '.\cimc-result.zip'
```

解压结果 ZIP，检查 `manifest.json` 中的失败图纸，再把成功图纸的三件套登记到 CIMC 审图任务中。说明书和商标图仍按 CIMC 原流程提供。
