# SolidWorks 证据提取程序包

本程序包从一个 SolidWorks 工程图（`.slddrw`）生成三个文件：

- `*_api.json`：通过 SolidWorks Drawing/Model API 直接提取的图纸、视图、注释、尺寸、表格、零部件和 Persistent Reference 证据。
- `*_spatial.json`：基于装配体、变换、包围盒、配合和几何关系计算的空间数据。
- `*_api.pdf`：由 SolidWorks `IModelDocExtension.SaveAs` 导出的图纸 PDF。

## 运行要求

- Windows x64。
- 已安装并激活 SolidWorks；此包按 SolidWorks 2023 SP2.1 的 Interop 编译。
- 工程图引用的装配体和零件仍位于 SolidWorks 能解析的位置。
- PowerShell 5.1 或更高版本。

## 使用

```powershell
powershell.exe -ExecutionPolicy Bypass -File .\Run-SolidWorksExtraction.ps1 `
  -DrawingPath 'D:\project\drawing.slddrw' `
  -OutputDirectory 'D:\project\extracted'
```

使用项目规则限制空间候选范围：

```powershell
powershell.exe -ExecutionPolicy Bypass -File .\Run-SolidWorksExtraction.ps1 `
  -DrawingPath 'D:\project\drawing.slddrw' `
  -OutputDirectory 'D:\project\extracted' `
  -RulesPath '.\rules\general_assembly_rules.json'
```

不传 `RulesPath` 时会沿用分析器的 legacy 全叶节点配对模式；大装配体可能明显变慢。包内 `rules` 是当前集装箱项目的规则样例，不能直接当成其他项目的审图结论。

运行包完整性检查：

```powershell
.\Verify-Package.ps1
```

`api.json` 是直接 API 证据，`spatial.json` 是派生空间数据，PDF 是视觉佐证；三者都不是最终自动审核结论。
