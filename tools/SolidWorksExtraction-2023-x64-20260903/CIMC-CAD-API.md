# CIMC SolidWorks 提取服务

上传包含 `.SLDDRW`、`.SLDASM` 和 `.SLDPRT` 的工程 ZIP。将工程交给 `sw-universal-parser` v1.1.3 或更高版本，再用 Python 和 `cadquery-ocp` 生成 CIMC 下游三件套。保留工程目录结构。每种 CIMC 图号使用各自的空间规则。

## 启动 CIMC 服务

在安装 Python 3.12 的主机上，从工具目录运行以下命令。默认从 `https://shanghai.idc.matrixorigin.cn:30140` 连接统一解析服务。下例显式设置此地址，并为包含多张大图的工程放宽服务端解析时间。

```powershell
python -m pip install -r .\requirements-offline.txt
$env:SW_PARSER_BASE_URL = 'https://shanghai.idc.matrixorigin.cn:30140'
$env:SW_PARSER_TIMEOUT_SEC = '900'
python .\cimc_cad_api.py --host 0.0.0.0 --port 8767
```

`SW_PARSER_TIMEOUT_SEC` 默认 900 秒。6 张图整包在 300 秒配置下实测超时。`CIMC_OCP_WORKERS` 默认 4，`CIMC_OCP_PAIR_TIMEOUT` 默认 90 秒。`CIMC_OCP_VOLUME_EPSILON_MM3` 的初始值为 `0.000001`，验收时以实际影子结果校准。CIMC 服务可部署在能访问统一解析服务的单独主机。由统一解析服务所在 Windows 主机负责 SolidWorks 会话。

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

运行状态为 `queued`、`extracting`、`converting`。终态为 `completed`、`partial`、`failed`。成功和部分成功时，结果 ZIP 包含 `manifest.json` 和每张成功图纸的三件套。任务状态记录统一服务任务 ID、服务耗时及各图离线计算耗时。重启会将中断的任务标为失败，可以重新提交。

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
