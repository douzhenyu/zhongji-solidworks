# CIMC 装配体解析服务

服务接收 SolidWorks 工程 ZIP，将工程提交给 `sw-universal-parser` v1.1.3 或更高版本，并用 `cadquery-ocp` 离线计算 STEP 空间证据。每张成功图纸输出结构 JSON、空间 JSON 和原样 PDF。

安装 `requirements-offline.txt` 后启动 `cimc_cad_api.py`。`SW_PARSER_BASE_URL` 默认指向 `https://shanghai.idc.matrixorigin.cn:30140`。完整的安装、运行参数和接口示例见 [部署说明](CIMC-CAD-API.md)。
