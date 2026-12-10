using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

internal static class SolidWorksDrawingExtractor
{
    private static readonly Dictionary<string, List<SheetMetalThicknessData>> SheetMetalThicknessCache =
        new Dictionary<string, List<SheetMetalThicknessData>>(StringComparer.OrdinalIgnoreCase);

    private sealed class Result
    {
        public string schemaVersion = "solidworks-drawing-direct/2.0";
        public string artifactType = "SOLIDWORKS_DRAWING_DIRECT";
        public string evidenceLayer = "DIRECT";
        public string extractorVersion = "2.0-evidence-binding-and-coverage";
        public string status = "PARTIAL";
        public string generatedAtUtc;
        public string solidWorksRevision;
        public string sourcePath;
        public string sourceSha256;
        public int openErrors;
        public int openWarnings;
        public string title;
        public int documentType;
        public string documentTypeName;
        public List<PropertyValue> customProperties = new List<PropertyValue>();
        public List<string> dependencies = new List<string>();
        public List<SheetData> sheets = new List<SheetData>();
        public List<ComponentData> referencedComponents = new List<ComponentData>();
        public List<AssemblyOccurrenceData> assemblyOccurrences = new List<AssemblyOccurrenceData>();
        public List<ViewOccurrenceData> viewOccurrences = new List<ViewOccurrenceData>();
        public int declaredViewCount;
        public int extractedViewCount;
        public string viewCountStatus;
        public ExportData pdfExport;
        public List<string> diagnostics = new List<string>();
    }

    private sealed class PropertyValue
    {
        public string name;
        public string rawValue;
        public string resolvedValue;
        public int resultCode;
        public bool wasResolved;
        public bool linked;
    }

    private sealed class SheetData
    {
        public string name;
        public int paperSize;
        public double widthMeters;
        public double heightMeters;
        public object[] properties;
        public string templateName;
        public string sheetFormatName;
        public string viewEnumerationMethod;
        public List<ViewData> views = new List<ViewData>();
    }

    private sealed class ViewData
    {
        public string name;
        public string uniqueName;
        public int type;
        public string typeName;
        public string orientationName;
        public string referencedModelName;
        public string referencedConfiguration;
        public string referencedDocumentPath;
        public int referencedConfigurationId;
        public string initialActiveReferencedConfiguration;
        public string activeReferencedConfiguration;
        public bool referenceConfigurationMatches;
        public bool referenceConfigurationActivationAttempted;
        public bool referenceConfigurationActivationSucceeded;
        public bool isModelOutOfDate;
        public bool isLightweight;
        public int suppressState;
        public string suppressStateName;
        public double scaleDecimal;
        public int useSheetScale;
        public object[] position;
        public object[] outline;
        public int annotationCount;
        public int noteCount;
        public int weldSymbolCount;
        public int displayDimensionCount;
        public int tableAnnotationCount;
        public int bendLineCount;
        public int lineCount;
        public string baseViewName;
        public string sectionName;
        public string sectionLabel;
        public object sectionDepthMm;
        public object[] sectionLineInfo;
        public string rootDrawingComponentName;
        public string rootOccurrenceId;
        public string objectCountStatus;
        public List<string> objectCountMismatches = new List<string>();
        public List<AnnotationData> annotations = new List<AnnotationData>();
        public List<NoteData> notes = new List<NoteData>();
        public List<WeldData> weldSymbols = new List<WeldData>();
        public List<DimensionData> dimensions = new List<DimensionData>();
        public List<TableData> tables = new List<TableData>();
        public List<string> diagnostics = new List<string>();
    }

    private sealed class AnnotationData
    {
        public string name;
        public int type;
        public string typeName;
        public int ownerType;
        public int visible;
        public string layer;
        public object[] position;
        public int attachedEntityCount;
        public object[] attachedEntityTypes;
        public List<AttachmentData> attachments = new List<AttachmentData>();
    }

    private sealed class NoteData
    {
        public string annotationName;
        public string noteName;
        public string text;
        public string propertyLinkedText;
        public string tagName;
        public bool visible;
        public bool behindSheet;
        public bool locked;
        public int textCount;
        public int leaderCount;
        public bool isBomBalloon;
        public string bomBalloonUpperText;
        public string bomBalloonLowerText;
        public object[] position;
        public object[] attachPosition;
        public string layer;
        public List<AttachmentData> attachments = new List<AttachmentData>();
        public List<LeaderData> leaders = new List<LeaderData>();
    }

    private sealed class WeldData
    {
        public string annotationName;
        public int textCount;
        public List<string> texts = new List<string>();
        public int leaderCount;
        public bool attached;
        public bool fieldWeld;
        public bool peripheral;
        public bool stagger;
        public bool symmetric;
        public int arrowSideContour;
        public int otherSideContour;
        public bool processPresent;
        public bool processReference;
        public int lineCount;
        public int arcCount;
        public int triangleCount;
        public List<object[]> symbolLines = new List<object[]>();
        public List<object[]> symbolArcs = new List<object[]>();
        public List<object[]> symbolTriangles = new List<object[]>();
        public object[] position;
        public string layer;
        public List<AttachmentData> attachments = new List<AttachmentData>();
        public List<LeaderData> leaders = new List<LeaderData>();
    }

    private sealed class AttachmentData
    {
        public int index;
        public int selectionType;
        public string selectionTypeName;
        public string geometryType;
        public string drawingComponentName;
        public string componentName;
        public string componentPath;
        public string referencedConfiguration;
        public string persistentReferenceBase64;
        public int persistentReferenceByteCount;
        public string persistentReferenceScope;
        public string persistentReferenceStatus;
        public string occurrenceId;
        public string bindingStatus;
        public object[] geometryParametersModel;
        public bool dangling;
    }

    private sealed class LeaderData
    {
        public int index;
        public object[] points;
    }

    private sealed class DimensionData
    {
        public string annotationName;
        public string selectionName;
        public string dimensionName;
        public string dimensionFullName;
        public int type;
        public int units;
        public bool usesDocumentUnits;
        public string textAll;
        public string prefix;
        public string suffix;
        public string calloutAbove;
        public string calloutBelow;
        public string lowerText;
        public object systemValue;
        public object value;
        public int toleranceType;
        public object toleranceValues;
        public object[] position;
        public string layer;
        public List<AttachmentData> attachments = new List<AttachmentData>();
    }

    private sealed class TableData
    {
        public int type;
        public string typeName;
        public int rowCount;
        public int columnCount;
        public int totalRowCount;
        public int totalColumnCount;
        public object[] position;
        public string layer;
        public string title;
        public string bomConfiguration;
        public List<string> bomConfigurations = new List<string>();
        public string bomReferencedModelName;
        public List<BomRowData> bomRows = new List<BomRowData>();
        public List<List<TableCell>> cells = new List<List<TableCell>>();
    }

    private sealed class BomRowData
    {
        public int row;
        public List<string> occurrenceIds = new List<string>();
        public List<string> componentNames = new List<string>();
        public List<string> componentPaths = new List<string>();
    }

    private sealed class TableCell
    {
        public int row;
        public int column;
        public string rawText;
        public string displayedText;
        public bool rowHidden;
        public bool columnHidden;
    }

    private sealed class ComponentData
    {
        public string viewName;
        public string occurrenceId;
        public string name;
        public string path;
        public string referencedConfiguration;
        public int suppressionState;
        public string suppressionStateName;
        public bool suppressed;
        public bool lightweight;
        public bool resolved;
        public bool fullyResolved;
        public bool hidden;
        public bool displayDataOutOfDate;
        public double[] totalTransform;
        public double[] approximateAssemblyBoundsMm;
        public string persistentReferenceBase64;
        public int persistentReferenceByteCount;
        public int documentType;
        public string materialName;
        public string materialDatabase;
        public List<SheetMetalThicknessData> sheetMetalThicknesses = new List<SheetMetalThicknessData>();
        public List<PropertyValue> customProperties = new List<PropertyValue>();
    }

    private sealed class AssemblyOccurrenceData
    {
        public string occurrenceId;
        public string name;
        public string path;
        public string referencedConfiguration;
        public string persistentReferenceBase64;
        public int persistentReferenceByteCount;
    }

    private sealed class ViewOccurrenceData
    {
        public string viewName;
        public string occurrenceId;
    }

    private sealed class SheetMetalThicknessData
    {
        public string featureName;
        public string featureType;
        public double thicknessMm;
        public string evidenceApi;
    }

    private sealed class PersistentReferenceData
    {
        public string base64;
        public int byteCount;
        public string scope;
        public string status;
    }

    private sealed class ExportData
    {
        public string path;
        public bool success;
        public int errors;
        public int warnings;
    }

    [STAThread]
    private static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        if (args.Length < 2 || args.Length > 3)
        {
            Console.Error.WriteLine("Usage: SolidWorksDrawingExtractor <input.slddrw> <output.json> [output.pdf]");
            return 2;
        }

        string input = Path.GetFullPath(args[0]);
        string jsonOutput = Path.GetFullPath(args[1]);
        string pdfOutput = args.Length == 3 ? Path.GetFullPath(args[2]) : null;
        Directory.CreateDirectory(Path.GetDirectoryName(jsonOutput));
        if (pdfOutput != null)
            Directory.CreateDirectory(Path.GetDirectoryName(pdfOutput));

        Result result = new Result();
        result.generatedAtUtc = DateTime.UtcNow.ToString("o");
        result.sourcePath = input;
        using (SHA256 sha256 = SHA256.Create())
        using (FileStream stream = File.OpenRead(input))
            result.sourceSha256 = BitConverter.ToString(sha256.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        ISldWorks app = null;
        IModelDoc2 model = null;

        try
        {
            Type applicationType = Type.GetTypeFromProgID("SldWorks.Application", true);
            app = (ISldWorks)Activator.CreateInstance(applicationType);
            app.Visible = false;
            result.solidWorksRevision = app.RevisionNumber();

            int errors = 0;
            int warnings = 0;
            int options = (int)swOpenDocOptions_e.swOpenDocOptions_Silent |
                          (int)swOpenDocOptions_e.swOpenDocOptions_ReadOnly;
            model = app.OpenDoc6(
                input,
                (int)swDocumentTypes_e.swDocDRAWING,
                options,
                "",
                ref errors,
                ref warnings);
            result.openErrors = errors;
            result.openWarnings = warnings;
            if (model == null)
                throw new InvalidOperationException("OpenDoc6 returned null.");

            result.title = model.GetTitle();
            result.documentType = model.GetType();
            result.documentTypeName = EnumName(typeof(swDocumentTypes_e), result.documentType);
            result.customProperties = ReadProperties(model.Extension.get_CustomPropertyManager(""), result.diagnostics, "drawing custom properties");
            result.dependencies = ToStringList(model.Extension.GetDependencies(true, true, false, true, true));

            IDrawingDoc drawing = (IDrawingDoc)model;
            string[] sheetNames = ToStringArray(drawing.GetSheetNames());
            result.declaredViewCount = Safe(delegate { return drawing.GetViewCount(); });
            ReadAllSheets(drawing, sheetNames, result);
            result.extractedViewCount = CountViews(result);
            result.viewCountStatus = result.declaredViewCount == result.extractedViewCount ? "MATCH" : "MISMATCH";
            if (result.viewCountStatus != "MATCH")
                result.diagnostics.Add("DRAWING_VIEW_COUNT_MISMATCH: IDrawingDoc.GetViewCount=" +
                    result.declaredViewCount + ", extracted=" + result.extractedViewCount + ".");
            BuildOccurrenceIndexes(result);
            ReconcileObjectCounts(result);

            if (pdfOutput != null)
            {
                int saveErrors = 0;
                int saveWarnings = 0;
                bool ok = model.Extension.SaveAs(
                    pdfOutput,
                    (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
                    (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
                    null,
                    ref saveErrors,
                    ref saveWarnings);
                result.pdfExport = new ExportData
                {
                    path = pdfOutput,
                    success = ok,
                    errors = saveErrors,
                    warnings = saveWarnings
                };
            }

            WriteJson(jsonOutput, result);
            Console.WriteLine("JSON={0}", jsonOutput);
            if (result.pdfExport != null)
                Console.WriteLine("PDF={0}; success={1}; errors={2}; warnings={3}", result.pdfExport.path, result.pdfExport.success, result.pdfExport.errors, result.pdfExport.warnings);
            Console.WriteLine("Sheets={0}; views={1}; notes={2}; weldSymbols={3}; dimensions={4}; tables={5}; components={6}",
                result.sheets.Count,
                CountViews(result),
                CountNotes(result),
                CountWelds(result),
                CountDimensions(result),
                CountTables(result),
                result.referencedComponents.Count);
            return 0;
        }
        catch (Exception ex)
        {
            result.diagnostics.Add(ex.ToString());
            try { WriteJson(jsonOutput, result); } catch { }
            Console.Error.WriteLine(ex.ToString());
            return 1;
        }
        finally
        {
            try
            {
                if (model != null && app != null)
                    app.CloseDoc(model.GetTitle());
            }
            catch { }
            try
            {
                if (app != null)
                    app.ExitApp();
            }
            catch { }
            if (model != null && Marshal.IsComObject(model))
                Marshal.FinalReleaseComObject(model);
            if (app != null && Marshal.IsComObject(app))
                Marshal.FinalReleaseComObject(app);
        }
    }

    private static void ReadAllSheets(IDrawingDoc drawing, string[] sheetNames, Result result)
    {
        object[] groupedViews = new object[0];
        try { groupedViews = ToRawObjectArray(drawing.GetViews()); }
        catch (Exception ex) { result.diagnostics.Add("IDrawingDoc.GetViews: " + ex.Message); }

        for (int index = 0; index < sheetNames.Length; index++)
        {
            string sheetName = sheetNames[index];
            try
            {
                drawing.ActivateSheet(sheetName);
                ISheet sheet = (ISheet)drawing.GetCurrentSheet();
                object[] views = index < groupedViews.Length ? ToRawObjectArray(groupedViews[index]) : new object[0];
                result.sheets.Add(ReadSheet(drawing, sheet, sheetName, result, views));
            }
            catch (Exception ex)
            {
                result.diagnostics.Add("sheet " + sheetName + ": " + ex.Message);
            }
        }
    }

    private static SheetData ReadSheet(IDrawingDoc drawing, ISheet sheet, string sheetName, Result result, object[] allViews)
    {
        SheetData data = new SheetData();
        data.name = sheetName;
        double width = 0;
        double height = 0;
        data.paperSize = sheet.GetSize(ref width, ref height);
        data.widthMeters = width;
        data.heightMeters = height;
        data.properties = ToObjectArray(sheet.GetProperties2());
        data.templateName = Safe(delegate { return sheet.GetTemplateName(); });
        data.sheetFormatName = Safe(delegate { return sheet.GetSheetFormatName(); });

        if (allViews != null && allViews.Length > 0)
        {
            data.viewEnumerationMethod = "IDrawingDoc.GetViews";
            foreach (object raw in allViews)
            {
                IView view = raw as IView;
                if (view != null) data.views.Add(ReadView(view, result));
            }
        }
        else
        {
            data.viewEnumerationMethod = "IDrawingDoc.GetFirstView/IView.GetNextView fallback";
            IView view = drawing.GetFirstView() as IView;
            int guard = 0;
            while (view != null && guard++ < 1000)
            {
                ViewData viewData = ReadView(view, result);
                data.views.Add(viewData);
                object next = null;
                try { next = view.GetNextView(); }
                catch (Exception ex) { viewData.diagnostics.Add("GetNextView: " + ex.Message); }
                view = next as IView;
            }
            if (guard >= 1000)
                result.diagnostics.Add("View traversal guard reached on sheet " + sheetName + ".");
        }
        return data;
    }

    private static ViewData ReadView(IView view, Result result)
    {
        ViewData data = new ViewData();
        data.name = Safe(delegate { return view.Name; });
        data.uniqueName = Safe(delegate { return view.GetUniqueName(); });
        data.type = Safe(delegate { return view.Type; });
        data.typeName = EnumName(typeof(swDrawingViewTypes_e), data.type);
        data.orientationName = Safe(delegate { return view.GetOrientationName(); });
        data.referencedModelName = Safe(delegate { return view.GetReferencedModelName(); });
        data.referencedConfiguration = Safe(delegate { return view.ReferencedConfiguration; });
        data.referencedConfigurationId = Safe(delegate { return view.ReferencedConfigurationID; });
        data.isModelOutOfDate = Safe(delegate { return view.IsModelOutOfDate(); });
        data.isLightweight = Safe(delegate { return view.IsLightweight(); });
        data.suppressState = Safe(delegate { return view.SuppressState; });
        data.suppressStateName = "ViewSuppressState(" + data.suppressState + ")";
        data.scaleDecimal = Safe(delegate { return view.ScaleDecimal; });
        data.useSheetScale = Safe(delegate { return view.UseSheetScale; });
        data.position = SafeArray(delegate { return view.Position; });
        data.outline = SafeArray(delegate { return view.GetOutline(); });
        data.annotationCount = Safe(delegate { return view.GetAnnotationCount(); });
        data.noteCount = Safe(delegate { return view.GetNoteCount(); });
        data.weldSymbolCount = Safe(delegate { return view.GetWeldSymbolCount(); });
        data.displayDimensionCount = Safe(delegate { return view.GetDisplayDimensionCount(); });
        data.tableAnnotationCount = Safe(delegate { return view.GetTableAnnotationCount(); });
        data.bendLineCount = Safe(delegate { return view.GetBendLineCount(); });
        data.lineCount = Safe(delegate { return view.GetLineCount(); });

        IView baseView = Safe(delegate { return view.GetBaseView() as IView; });
        data.baseViewName = baseView == null ? null : Safe(delegate { return baseView.Name; });
        IDrSection section = Safe(delegate { return view.GetSection() as IDrSection; });
        if (section != null)
        {
            data.sectionName = Safe(delegate { return section.GetName(); });
            data.sectionLabel = Safe(delegate { return section.GetLabel(); });
            data.sectionDepthMm = Normalize(Safe(delegate { return section.SectionDepth * 1000.0; }));
            data.sectionLineInfo = SafeArray(delegate { return section.GetLineInfo(); });
        }
        IView occurrenceRootView = baseView ?? view;
        IDrawingComponent rootDrawingComponent = Safe(delegate { return occurrenceRootView.RootDrawingComponent; });
        if (rootDrawingComponent != null)
        {
            data.rootDrawingComponentName = Safe(delegate { return rootDrawingComponent.Name; });
            IComponent2 rootComponent = Safe(delegate { return rootDrawingComponent.Component; });
            if (rootComponent != null)
                data.rootOccurrenceId = StableOccurrenceId(
                    Safe(delegate { return rootComponent.GetPathName(); }),
                    Safe(delegate { return rootComponent.ReferencedConfiguration; }),
                    Safe(delegate { return rootComponent.Name2; }));
        }

        try
        {
            IModelDoc2 referenced = view.ReferencedDocument;
            if (referenced != null)
            {
                data.referencedDocumentPath = referenced.GetPathName();
                IConfiguration activeConfiguration = Safe(delegate { return referenced.ConfigurationManager.ActiveConfiguration; });
                data.initialActiveReferencedConfiguration = activeConfiguration == null ? null : Safe(delegate { return activeConfiguration.Name; });
                if (!String.IsNullOrEmpty(data.referencedConfiguration) &&
                    !String.Equals(data.referencedConfiguration, data.initialActiveReferencedConfiguration, StringComparison.OrdinalIgnoreCase))
                {
                    data.referenceConfigurationActivationAttempted = true;
                    data.referenceConfigurationActivationSucceeded = Safe(delegate { return referenced.ShowConfiguration2(data.referencedConfiguration); });
                }
                IConfiguration extractionConfiguration = Safe(delegate { return referenced.ConfigurationManager.ActiveConfiguration; });
                data.activeReferencedConfiguration = extractionConfiguration == null ? null : Safe(delegate { return extractionConfiguration.Name; });
                data.referenceConfigurationMatches = String.Equals(data.referencedConfiguration,
                    data.activeReferencedConfiguration, StringComparison.OrdinalIgnoreCase);
                if (!data.referenceConfigurationMatches)
                    data.diagnostics.Add("Referenced configuration mismatch: view=" + data.referencedConfiguration +
                        ", initialActiveModel=" + data.initialActiveReferencedConfiguration +
                        ", extractionActiveModel=" + data.activeReferencedConfiguration +
                        ", activationSuccess=" + data.referenceConfigurationActivationSucceeded + ".");
                if (data.isModelOutOfDate)
                    data.diagnostics.Add("View reports IsModelOutOfDate=true.");
                if (data.isLightweight)
                    data.diagnostics.Add("View reports IsLightweight=true; geometry evidence may require resolution.");
                ReadReferencedComponents(view, referenced, data, result);
            }
        }
        catch (Exception ex) { data.diagnostics.Add("ReferencedDocument: " + ex.Message); }

        ReadAnnotations(view, data);
        ReadNotes(view, data);
        ReadWeldSymbols(view, data);
        ReadDimensions(view, data);
        ReadTables(view, data);
        return data;
    }

    private static void ReadAnnotations(IView view, ViewData data)
    {
        try
        {
            object raw = view.GetAnnotations();
            foreach (object item in ToRawObjectArray(raw))
            {
                IAnnotation ann = item as IAnnotation;
                if (ann == null) continue;
                AnnotationData a = new AnnotationData();
                a.name = Safe(delegate { return ann.GetName(); });
                a.type = Safe(delegate { return ann.GetType(); });
                a.typeName = EnumName(typeof(swAnnotationType_e), a.type);
                a.ownerType = Safe(delegate { return ann.OwnerType; });
                a.visible = Safe(delegate { return ann.Visible; });
                a.layer = Safe(delegate { return ann.Layer; });
                a.position = SafeArray(delegate { return ann.GetPosition(); });
                a.attachedEntityCount = Safe(delegate { return ann.GetAttachedEntityCount3(); });
                a.attachedEntityTypes = SafeArray(delegate { return ann.GetAttachedEntityTypes(); });
                a.attachments = ReadAttachments(ann, view);
                data.annotations.Add(a);
            }
        }
        catch (Exception ex) { data.diagnostics.Add("annotations: " + ex.Message); }
    }

    private static void ReadNotes(IView view, ViewData data)
    {
        try
        {
            INote note = view.GetFirstNote() as INote;
            int guard = 0;
            while (note != null && guard++ < 10000)
            {
                NoteData n = new NoteData();
                IAnnotation ann = Safe(delegate { return (IAnnotation)note.GetAnnotation(); });
                n.annotationName = ann == null ? null : Safe(delegate { return ann.GetName(); });
                n.noteName = Safe(delegate { return note.GetName(); });
                n.text = Safe(delegate { return note.GetText(); });
                n.propertyLinkedText = Safe(delegate { return note.PropertyLinkedText; });
                n.tagName = Safe(delegate { return note.TagName; });
                n.visible = Safe(delegate { return note.Visible; });
                n.behindSheet = Safe(delegate { return note.BehindSheet; });
                n.locked = Safe(delegate { return note.LockPosition; });
                n.textCount = Safe(delegate { return note.GetTextCount(); });
                n.leaderCount = Safe(delegate { return note.GetLeaderCount(); });
                n.isBomBalloon = Safe(delegate { return note.IsBomBalloon(); });
                if (n.isBomBalloon)
                {
                    n.bomBalloonUpperText = Safe(delegate { return note.GetBomBalloonText(true); });
                    n.bomBalloonLowerText = Safe(delegate { return note.GetBomBalloonText(false); });
                }
                n.attachPosition = SafeArray(delegate { return note.GetAttachPos(); });
                if (ann != null)
                {
                    n.position = SafeArray(delegate { return ann.GetPosition(); });
                    n.layer = Safe(delegate { return ann.Layer; });
                    n.attachments = ReadAttachments(ann, view);
                    n.leaders = ReadLeaders(ann);
                }
                data.notes.Add(n);
                note = note.GetNext() as INote;
            }
        }
        catch (Exception ex) { data.diagnostics.Add("notes: " + ex.Message); }
    }

    private static void ReadWeldSymbols(IView view, ViewData data)
    {
        try
        {
            IWeldSymbol weld = view.GetFirstWeldSymbol() as IWeldSymbol;
            int guard = 0;
            while (weld != null && guard++ < 10000)
            {
                WeldData w = new WeldData();
                IAnnotation ann = Safe(delegate { return (IAnnotation)weld.GetAnnotation(); });
                w.annotationName = ann == null ? null : Safe(delegate { return ann.GetName(); });
                w.textCount = Safe(delegate { return weld.GetTextCount(); });
                for (int i = 0; i < w.textCount; i++)
                {
                    int index = i;
                    w.texts.Add(Safe(delegate { return weld.GetTextAtIndex(index); }));
                }
                w.leaderCount = Safe(delegate { return weld.GetLeaderCount(); });
                w.attached = Safe(delegate { return weld.IsAttached(); });
                w.fieldWeld = Safe(delegate { return weld.GetFieldWeld(); }) != 0;
                w.peripheral = Safe(delegate { return weld.GetPeripheral(); });
                w.stagger = Safe(delegate { return weld.GetStagger(); });
                w.symmetric = Safe(delegate { return weld.GetSymmetric(); }) != 0;
                w.arrowSideContour = Safe(delegate { return weld.GetContour(true); });
                w.otherSideContour = Safe(delegate { return weld.GetContour(false); });
                w.processPresent = Safe(delegate { return weld.GetProcess(); });
                w.processReference = Safe(delegate { return weld.GetProcessReference(); });
                w.lineCount = Safe(delegate { return weld.GetLineCount(); });
                w.arcCount = Safe(delegate { return weld.GetArcCount(); });
                w.triangleCount = Safe(delegate { return weld.GetTriangleCount(); });
                for (int i = 0; i < w.lineCount; i++)
                {
                    int index = i;
                    w.symbolLines.Add(SafeArray(delegate { return weld.GetLineAtIndex(index); }));
                }
                for (int i = 0; i < w.arcCount; i++)
                {
                    int index = i;
                    w.symbolArcs.Add(SafeArray(delegate { return weld.GetArcAtIndex(index); }));
                }
                for (int i = 0; i < w.triangleCount; i++)
                {
                    int index = i;
                    w.symbolTriangles.Add(SafeArray(delegate { return weld.GetTriangleAtIndex(index); }));
                }
                if (ann != null)
                {
                    w.position = SafeArray(delegate { return ann.GetPosition(); });
                    w.layer = Safe(delegate { return ann.Layer; });
                    w.attachments = ReadAttachments(ann, view);
                    w.leaders = ReadLeaders(ann);
                }
                data.weldSymbols.Add(w);
                weld = weld.GetNext() as IWeldSymbol;
            }
        }
        catch (Exception ex) { data.diagnostics.Add("weld symbols: " + ex.Message); }
    }

    private static List<LeaderData> ReadLeaders(IAnnotation ann)
    {
        List<LeaderData> result = new List<LeaderData>();
        int count = Safe(delegate { return ann.GetLeaderCount(); });
        for (int i = 0; i < count; i++)
        {
            int index = i;
            result.Add(new LeaderData
            {
                index = index,
                points = SafeArray(delegate { return ann.GetLeaderPointsAtIndex(index); })
            });
        }
        return result;
    }

    private static List<AttachmentData> ReadAttachments(IAnnotation ann, IView view)
    {
        List<AttachmentData> result = new List<AttachmentData>();
        object[] entities = ToRawObjectArray(Safe(delegate { return ann.GetAttachedEntities3(); }));
        object[] types = SafeArray(delegate { return ann.GetAttachedEntityTypes(); });
        int count = Math.Max(entities.Length, types.Length);
        for (int i = 0; i < count; i++)
        {
            object raw = i < entities.Length ? entities[i] : null;
            int selectionType = 0;
            if (i < types.Length && types[i] != null)
                Int32.TryParse(Convert.ToString(types[i]), out selectionType);

            IEntity entity = raw as IEntity;
            ISilhouetteEdge silhouette = raw as ISilhouetteEdge;
            if (entity == null && silhouette != null)
                entity = Safe(delegate { return silhouette.GetFace() as IEntity; });

            IDrawingComponent drawingComponent = entity == null ? null :
                Safe(delegate { return entity.GetDrawingComponent((View)view); });
            IComponent2 component = drawingComponent == null ? null :
                Safe(delegate { return drawingComponent.Component; });
            if (component == null && entity != null)
                component = Safe(delegate { return entity.IGetComponent2(); });

            PersistentReferenceData persistent = ReadPersistentReference(raw, entity, component, view);
            bool dangling = raw == null || selectionType == (int)swSelectType_e.swSelNOTHING;
            result.Add(new AttachmentData
            {
                index = i,
                selectionType = selectionType,
                selectionTypeName = EnumName(typeof(swSelectType_e), selectionType),
                geometryType = GeometryType(raw),
                drawingComponentName = drawingComponent == null ? null : Safe(delegate { return drawingComponent.Name; }),
                componentName = component == null ? null : Safe(delegate { return component.Name2; }),
                componentPath = component == null ? null : Safe(delegate { return component.GetPathName(); }),
                referencedConfiguration = component == null ? null : Safe(delegate { return component.ReferencedConfiguration; }),
                persistentReferenceBase64 = persistent.base64,
                persistentReferenceByteCount = persistent.byteCount,
                persistentReferenceScope = persistent.scope,
                persistentReferenceStatus = persistent.status,
                occurrenceId = component == null ? null : StableOccurrenceId(
                    Safe(delegate { return component.GetPathName(); }),
                    Safe(delegate { return component.ReferencedConfiguration; }),
                    Safe(delegate { return component.Name2; })),
                bindingStatus = dangling ? "DANGLING" :
                    (persistent.status == "exact" && component != null ? "BOUND" :
                    (persistent.status != null && persistent.status.StartsWith("error:") ? "FAILED" : "AMBIGUOUS")),
                geometryParametersModel = GeometryParameters(raw),
                dangling = dangling
            });
        }
        return result;
    }

    private static string GeometryType(object value)
    {
        if (value == null) return "None";
        if (value is ISilhouetteEdge) return "SilhouetteEdge";
        if (value is IFace2) return "Face";
        if (value is IEdge) return "Edge";
        if (value is IVertex) return "Vertex";
        if (value is ISketchSegment) return "SketchSegment";
        if (value is ISketchPoint) return "SketchPoint";
        return value.GetType().Name;
    }

    private static object[] GeometryParameters(object value)
    {
        IVertex vertex = value as IVertex;
        if (vertex != null) return SafeArray(delegate { return vertex.GetPoint(); });
        IEdge edge = value as IEdge;
        if (edge != null)
        {
            ICurveParamData parameters = Safe(delegate { return edge.GetCurveParams3(); });
            if (parameters == null) return new object[0];
            return new object[] {
                Normalize(parameters.StartPoint), Normalize(parameters.EndPoint),
                parameters.UMinValue, parameters.UMaxValue, parameters.CurveType
            };
        }
        IFace2 face = value as IFace2;
        if (face != null) return SafeArray(delegate { return face.GetBox(); });
        ISilhouetteEdge silhouette = value as ISilhouetteEdge;
        if (silhouette != null)
        {
            IFace2 silhouetteFace = Safe(delegate { return silhouette.GetFace() as IFace2; });
            return silhouetteFace == null ? new object[0] : SafeArray(delegate { return silhouetteFace.GetBox(); });
        }
        return new object[0];
    }

    private static DimensionData CaptureDimension(IDisplayDimension display, IView view)
    {
        DimensionData d = new DimensionData();
        if (display == null) return d;
        IAnnotation ann = Safe(delegate { return (IAnnotation)display.GetAnnotation(); });
        IDimension dim = Safe(delegate { return display.GetDimension2(0); });
        d.annotationName = ann == null ? null : Safe(delegate { return ann.GetName(); });
        d.selectionName = Safe(delegate { return display.GetNameForSelection(); });
        d.type = Safe(delegate { return display.Type2; });
        d.units = Safe(delegate { return display.GetUnits(); });
        d.usesDocumentUnits = Safe(delegate { return display.GetUseDocUnits(); });
        d.textAll = Safe(delegate { return display.GetText((int)swDimensionTextParts_e.swDimensionTextAll); });
        d.prefix = Safe(delegate { return display.GetText((int)swDimensionTextParts_e.swDimensionTextPrefix); });
        d.suffix = Safe(delegate { return display.GetText((int)swDimensionTextParts_e.swDimensionTextSuffix); });
        d.calloutAbove = Safe(delegate { return display.GetText((int)swDimensionTextParts_e.swDimensionTextCalloutAbove); });
        d.calloutBelow = Safe(delegate { return display.GetText((int)swDimensionTextParts_e.swDimensionTextCalloutBelow); });
        d.lowerText = Safe(delegate { return display.GetLowerText(); });
        if (ann != null)
        {
            d.position = SafeArray(delegate { return ann.GetPosition(); });
            d.layer = Safe(delegate { return ann.Layer; });
            d.attachments = ReadAttachments(ann, view);
        }
        if (dim != null)
        {
            d.dimensionName = Safe(delegate { return dim.Name; });
            d.dimensionFullName = Safe(delegate { return dim.FullName; });
            d.systemValue = Normalize(Safe(delegate { return dim.GetSystemValue3((int)swInConfigurationOpts_e.swThisConfiguration, null); }));
            d.value = Normalize(Safe(delegate { return dim.GetValue3((int)swInConfigurationOpts_e.swThisConfiguration, null); }));
            d.toleranceType = Safe(delegate { return dim.GetToleranceType(); });
            d.toleranceValues = Normalize(Safe(delegate { return dim.GetToleranceValues(); }));
        }
        return d;
    }

    private static void ReadDimensions(IView view, ViewData data)
    {
        try
        {
            IDisplayDimension display = Safe(delegate { return view.GetFirstDisplayDimension5(); });
            int guard = 0;
            while (display != null && guard++ < 10000)
            {
                data.dimensions.Add(CaptureDimension(display, view));
                display = Safe(delegate { return display.GetNext5(); });
            }

            // Some section/detail dimensions are counted by GetDisplayDimensionCount but
            // are not linked into the GetFirstDisplayDimension5/GetNext5 chain. Recover
            // them from the view's annotations so the audit sees every displayed value.
            HashSet<string> captured = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (DimensionData existing in data.dimensions)
                if (!String.IsNullOrEmpty(existing.annotationName)) captured.Add(existing.annotationName);
            foreach (object raw in ToRawObjectArray(Safe(delegate { return view.GetAnnotations(); })))
            {
                IAnnotation ann = raw as IAnnotation;
                if (ann == null || Safe(delegate { return ann.GetType(); }) != (int)swAnnotationType_e.swDisplayDimension) continue;
                string name = Safe(delegate { return ann.GetName(); });
                if (!String.IsNullOrEmpty(name) && captured.Contains(name)) continue;
                IDisplayDimension orphan = Safe(delegate { return ann.GetSpecificAnnotation() as IDisplayDimension; });
                if (orphan == null) continue;
                data.dimensions.Add(CaptureDimension(orphan, view));
                if (!String.IsNullOrEmpty(name)) captured.Add(name);
            }
        }
        catch (Exception ex) { data.diagnostics.Add("dimensions: " + ex.Message); }
    }

    private static void ReadTables(IView view, ViewData data)
    {
        try
        {
            ITableAnnotation table = view.GetFirstTableAnnotation();
            int guard = 0;
            while (table != null && guard++ < 1000)
            {
                TableData t = new TableData();
                t.type = Safe(delegate { return table.Type; });
                t.typeName = EnumName(typeof(swTableAnnotationType_e), t.type);
                t.rowCount = Safe(delegate { return table.RowCount; });
                t.columnCount = Safe(delegate { return table.ColumnCount; });
                t.totalRowCount = Safe(delegate { return table.TotalRowCount; });
                t.totalColumnCount = Safe(delegate { return table.TotalColumnCount; });
                t.title = Safe(delegate { return table.Title; });
                IAnnotation ann = Safe(delegate { return (IAnnotation)table.GetAnnotation(); });
                if (ann != null)
                {
                    t.position = SafeArray(delegate { return ann.GetPosition(); });
                    t.layer = Safe(delegate { return ann.Layer; });
                }
                int rows = Math.Min(t.totalRowCount > 0 ? t.totalRowCount : t.rowCount, 2000);
                int columns = Math.Min(t.totalColumnCount > 0 ? t.totalColumnCount : t.columnCount, 200);
                for (int r = 0; r < rows; r++)
                {
                    List<TableCell> row = new List<TableCell>();
                    for (int c = 0; c < columns; c++)
                    {
                        int rr = r;
                        int cc = c;
                        TableCell cell = new TableCell();
                        cell.row = r;
                        cell.column = c;
                        cell.rawText = Safe(delegate { return table.get_Text2(rr, cc, true); });
                        cell.displayedText = Safe(delegate { return table.get_DisplayedText2(rr, cc, true); });
                        cell.rowHidden = Safe(delegate { return table.get_RowHidden(rr); });
                        cell.columnHidden = Safe(delegate { return table.get_ColumnHidden(cc); });
                        row.Add(cell);
                    }
                    t.cells.Add(row);
                }
                IBomTableAnnotation bom = table as IBomTableAnnotation;
                if (bom != null)
                {
                    IBomFeature feature = Safe(delegate { return bom.BomFeature; });
                    t.bomConfiguration = feature == null ? null : Safe(delegate { return feature.Configuration; });
                    t.bomReferencedModelName = feature == null ? null : Safe(delegate { return feature.GetReferencedModelName(); });
                    if (feature != null)
                    {
                        try
                        {
                            object visibleConfigurations = null;
                            t.bomConfigurations.AddRange(ToStringArray(
                                feature.GetConfigurations(false, ref visibleConfigurations)));
                            if (String.IsNullOrEmpty(t.bomConfiguration) && t.bomConfigurations.Count > 0)
                                t.bomConfiguration = t.bomConfigurations[0];
                        }
                        catch (Exception ex) { data.diagnostics.Add("BOM configurations: " + ex.Message); }
                    }
                    for (int r = 0; r < rows; r++)
                    {
                        int rowIndex = r;
                        BomRowData bomRow = new BomRowData { row = r };
                        foreach (object rawComponent in ToRawObjectArray(Safe(delegate { return bom.GetComponents2(rowIndex, t.bomConfiguration ?? ""); })))
                        {
                            IComponent2 component = rawComponent as IComponent2;
                            if (component == null) continue;
                            string name = Safe(delegate { return component.Name2; });
                            string path = Safe(delegate { return component.GetPathName(); });
                            string configuration = Safe(delegate { return component.ReferencedConfiguration; });
                            bomRow.componentNames.Add(name);
                            bomRow.componentPaths.Add(path);
                            bomRow.occurrenceIds.Add(StableOccurrenceId(path, configuration, name));
                        }
                        if (bomRow.occurrenceIds.Count > 0) t.bomRows.Add(bomRow);
                    }
                }
                data.tables.Add(t);
                table = table.GetNext();
            }
        }
        catch (Exception ex) { data.diagnostics.Add("tables: " + ex.Message); }
    }

    private static void ReadReferencedComponents(IView view, IModelDoc2 referenced, ViewData viewData, Result result)
    {
        if (referenced.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY)
            return;
        try
        {
            IAssemblyDoc assembly = (IAssemblyDoc)referenced;
            object[] components = ToRawObjectArray(assembly.GetComponents(false));
            foreach (object raw in components)
            {
                IComponent2 component = raw as IComponent2;
                if (component == null) continue;
                ComponentData c = new ComponentData();
                c.viewName = viewData.name;
                c.name = Safe(delegate { return component.Name2; });
                c.path = Safe(delegate { return component.GetPathName(); });
                c.referencedConfiguration = Safe(delegate { return component.ReferencedConfiguration; });
                c.suppressionState = Safe(delegate { return component.GetSuppression2(); });
                c.suppressionStateName = EnumName(typeof(swComponentSuppressionState_e), c.suppressionState);
                c.suppressed = c.suppressionState == (int)swComponentSuppressionState_e.swComponentSuppressed;
                c.lightweight = c.suppressionState == (int)swComponentSuppressionState_e.swComponentLightweight ||
                    c.suppressionState == (int)swComponentSuppressionState_e.swComponentFullyLightweight;
                c.resolved = c.suppressionState == (int)swComponentSuppressionState_e.swComponentResolved ||
                    c.suppressionState == (int)swComponentSuppressionState_e.swComponentFullyResolved;
                c.fullyResolved = c.suppressionState == (int)swComponentSuppressionState_e.swComponentFullyResolved;
                c.hidden = Safe(delegate { return component.IsHidden(true); });
                c.displayDataOutOfDate = Safe(delegate { return component.IsDisplayDataOutOfDate(); }) != 0;
                c.totalTransform = ToDoubleArray(Safe(delegate { return component.GetTotalTransform(false).ArrayData; }));
                c.approximateAssemblyBoundsMm = ScaleDoubleArray(Safe(delegate { return component.GetBox(false, false); }), 1000.0);
                PersistentReferenceData componentReference = ReadPersistentReference(referenced.Extension, component, "assembly-component");
                c.persistentReferenceBase64 = componentReference.base64;
                c.persistentReferenceByteCount = componentReference.byteCount;
                IModelDoc2 componentDoc = Safe(delegate { return component.GetModelDoc2() as IModelDoc2; });
                if (componentDoc != null)
                {
                    c.documentType = Safe(delegate { return componentDoc.GetType(); });
                    c.customProperties = ReadProperties(componentDoc.Extension.get_CustomPropertyManager(c.referencedConfiguration ?? ""), result.diagnostics, "component " + c.name);
                    if (c.documentType == (int)swDocumentTypes_e.swDocPART)
                    {
                        try
                        {
                            string database = "";
                            IPartDoc part = (IPartDoc)componentDoc;
                            c.materialName = part.GetMaterialPropertyName2(c.referencedConfiguration ?? "", out database);
                            c.materialDatabase = database;
                            c.sheetMetalThicknesses = ReadSheetMetalThicknesses(component, componentDoc, result.diagnostics);
                        }
                        catch (Exception ex) { result.diagnostics.Add("material " + c.name + ": " + ex.Message); }
                    }
                }
                result.referencedComponents.Add(c);
            }
        }
        catch (Exception ex) { viewData.diagnostics.Add("assembly components: " + ex.Message); }
    }

    private static List<PropertyValue> ReadProperties(ICustomPropertyManager manager, List<string> diagnostics, string context)
    {
        List<PropertyValue> values = new List<PropertyValue>();
        if (manager == null) return values;
        try
        {
            string[] names = ToStringArray(manager.GetNames());
            foreach (string name in names)
            {
                string raw = "";
                string resolved = "";
                bool wasResolved = false;
                bool linked = false;
                int code = manager.Get6(name, false, out raw, out resolved, out wasResolved, out linked);
                values.Add(new PropertyValue
                {
                    name = name,
                    rawValue = raw,
                    resolvedValue = resolved,
                    resultCode = code,
                    wasResolved = wasResolved,
                    linked = linked
                });
            }
        }
        catch (Exception ex) { diagnostics.Add(context + ": " + ex.Message); }
        return values;
    }

    private static List<SheetMetalThicknessData> ReadSheetMetalThicknesses(
        IComponent2 component, IModelDoc2 componentDoc, List<string> diagnostics)
    {
        string key = Safe(delegate { return component.GetPathName(); }) + "|" +
            Safe(delegate { return component.ReferencedConfiguration; });
        List<SheetMetalThicknessData> cached;
        if (SheetMetalThicknessCache.TryGetValue(key, out cached)) return cached;

        List<SheetMetalThicknessData> values = new List<SheetMetalThicknessData>();
        try
        {
            bool hasSheetMetalBody = false;
            object bodyInfo = null;
            foreach (object rawBody in ToRawObjectArray(component.GetBodies3((int)swBodyType_e.swSolidBody, out bodyInfo)))
            {
                IBody2 body = rawBody as IBody2;
                if (body != null && Safe(delegate { return body.IsSheetMetal(); }))
                    hasSheetMetalBody = true;
            }

            IFeature feature = Safe(delegate { return component.FirstFeature(); });
            int guard = 0;
            while (feature != null && guard++ < 10000)
            {
                string featureType = Safe(delegate { return feature.GetTypeName2(); });
                object definition = Safe(delegate { return feature.GetDefinition(); });
                ISheetMetalFeatureData sheetMetal = definition as ISheetMetalFeatureData;
                if (sheetMetal != null)
                {
                    double thickness = Safe(delegate { return sheetMetal.Thickness; });
                    if (thickness > 0)
                    {
                        values.Add(new SheetMetalThicknessData
                        {
                            featureName = Safe(delegate { return feature.Name; }),
                            featureType = featureType,
                            thicknessMm = thickness * 1000.0,
                            evidenceApi = "IFeature.GetDefinition/ISheetMetalFeatureData.Thickness"
                        });
                    }
                }
                feature = Safe(delegate { return feature.GetNextFeature() as IFeature; });
            }
            if (hasSheetMetalBody && values.Count == 0)
                diagnostics.Add("sheet metal " + key + ": IBody2.IsSheetMetal=true but no readable ISheetMetalFeatureData.Thickness.");
        }
        catch (Exception ex)
        {
            diagnostics.Add("sheet metal " + key + ": " + ex.Message);
        }
        SheetMetalThicknessCache[key] = values;
        return values;
    }

    private static PersistentReferenceData ReadPersistentReference(
        object raw, IEntity entity, IComponent2 component, IView view)
    {
        if (raw == null)
            return new PersistentReferenceData { status = "dangling-or-null" };
        object target = entity ?? raw;
        IModelDoc2 componentDoc = component == null ? null : Safe(delegate { return component.GetModelDoc2() as IModelDoc2; });
        if (componentDoc != null)
        {
            PersistentReferenceData componentReference = ReadPersistentReference(componentDoc.Extension, target, "component-model");
            if (componentReference.byteCount > 0) return componentReference;
        }
        IModelDoc2 referenced = Safe(delegate { return view.ReferencedDocument; });
        if (referenced != null)
        {
            PersistentReferenceData referencedReference = ReadPersistentReference(referenced.Extension, target, "view-referenced-model");
            if (referencedReference.byteCount > 0) return referencedReference;
        }
        return new PersistentReferenceData { scope = "component-model/view-referenced-model", status = "unavailable" };
    }

    private static PersistentReferenceData ReadPersistentReference(
        IModelDocExtension extension, object target, string scope)
    {
        PersistentReferenceData result = new PersistentReferenceData { scope = scope, status = "unavailable" };
        if (extension == null || target == null) return result;
        try
        {
            byte[] bytes = ToByteArray(extension.GetPersistReference3(target));
            result.byteCount = bytes.Length;
            if (bytes.Length > 0)
            {
                result.base64 = Convert.ToBase64String(bytes);
                result.status = "exact";
            }
        }
        catch (Exception ex)
        {
            result.status = "error:" + ex.GetType().Name;
        }
        return result;
    }

    private static byte[] ToByteArray(object value)
    {
        if (value == null) return new byte[0];
        byte[] bytes = value as byte[];
        if (bytes != null) return bytes;
        Array array = value as Array;
        if (array == null) return new byte[0];
        byte[] result = new byte[array.Length];
        int i = 0;
        foreach (object item in array)
        {
            try { result[i++] = Convert.ToByte(item); }
            catch { return new byte[0]; }
        }
        return result;
    }

    private static double[] ToDoubleArray(object value)
    {
        if (value == null) return new double[0];
        Array array = value as Array;
        if (array == null)
        {
            try { return new double[] { Convert.ToDouble(value) }; }
            catch { return new double[0]; }
        }
        List<double> result = new List<double>();
        foreach (object item in array)
        {
            try { result.Add(Convert.ToDouble(item)); }
            catch { }
        }
        return result.ToArray();
    }

    private static double[] ScaleDoubleArray(object value, double scale)
    {
        double[] result = ToDoubleArray(value);
        for (int i = 0; i < result.Length; i++) result[i] *= scale;
        return result;
    }

    private static string EnumName(Type enumType, int value)
    {
        string name = Enum.GetName(enumType, value);
        return name ?? ("Unknown(" + value + ")");
    }

    private static T Safe<T>(Func<T> getter)
    {
        try { return getter(); }
        catch { return default(T); }
    }

    private static object[] SafeArray(Func<object> getter)
    {
        try { return ToObjectArray(getter()); }
        catch { return new object[0]; }
    }

    private static object[] ToObjectArray(object value)
    {
        if (value == null) return new object[0];
        Array array = value as Array;
        if (array == null) return new object[] { Normalize(value) };
        object[] result = new object[array.Length];
        int i = 0;
        foreach (object item in array)
            result[i++] = Normalize(item);
        return result;
    }

    private static object[] ToRawObjectArray(object value)
    {
        if (value == null) return new object[0];
        Array array = value as Array;
        if (array == null) return new object[] { value };
        object[] result = new object[array.Length];
        int i = 0;
        foreach (object item in array)
            result[i++] = item;
        return result;
    }

    private static string[] ToStringArray(object value)
    {
        object[] source = ToObjectArray(value);
        List<string> result = new List<string>();
        foreach (object item in source)
            if (item != null) result.Add(Convert.ToString(item));
        return result.ToArray();
    }

    private static List<string> ToStringList(object value)
    {
        return new List<string>(ToStringArray(value));
    }

    private static object Normalize(object value)
    {
        if (value == null) return null;
        Array array = value as Array;
        if (array != null) return ToObjectArray(array);
        if (Marshal.IsComObject(value)) return value.ToString();
        return value;
    }

    private static string StableOccurrenceId(string path, string configuration, string name)
    {
        string identity = (path ?? "") + "|" + (configuration ?? "") + "|" + (name ?? "");
        using (SHA256 sha256 = SHA256.Create())
        {
            byte[] bytes = sha256.ComputeHash(Encoding.UTF8.GetBytes(identity.ToUpperInvariant()));
            return "occ:" + BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant().Substring(0, 24);
        }
    }

    private static void BuildOccurrenceIndexes(Result result)
    {
        Dictionary<string, AssemblyOccurrenceData> unique =
            new Dictionary<string, AssemblyOccurrenceData>(StringComparer.OrdinalIgnoreCase);
        HashSet<string> viewKeys = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (ComponentData component in result.referencedComponents)
        {
            component.occurrenceId = StableOccurrenceId(component.path, component.referencedConfiguration, component.name);
            if (!unique.ContainsKey(component.occurrenceId))
            {
                unique.Add(component.occurrenceId, new AssemblyOccurrenceData
                {
                    occurrenceId = component.occurrenceId,
                    name = component.name,
                    path = component.path,
                    referencedConfiguration = component.referencedConfiguration,
                    persistentReferenceBase64 = component.persistentReferenceBase64,
                    persistentReferenceByteCount = component.persistentReferenceByteCount
                });
            }
            string viewKey = (component.viewName ?? "") + "|" + component.occurrenceId;
            if (viewKeys.Add(viewKey))
                result.viewOccurrences.Add(new ViewOccurrenceData
                {
                    viewName = component.viewName,
                    occurrenceId = component.occurrenceId
                });
        }
        result.assemblyOccurrences.AddRange(unique.Values);
        result.assemblyOccurrences.Sort(delegate(AssemblyOccurrenceData a, AssemblyOccurrenceData b)
        {
            return String.Compare(a.occurrenceId, b.occurrenceId, StringComparison.OrdinalIgnoreCase);
        });
        result.viewOccurrences.Sort(delegate(ViewOccurrenceData a, ViewOccurrenceData b)
        {
            return String.Compare((a.viewName ?? "") + "|" + a.occurrenceId,
                (b.viewName ?? "") + "|" + b.occurrenceId, StringComparison.OrdinalIgnoreCase);
        });
    }

    private static void ReconcileObjectCounts(Result result)
    {
        int mismatches = 0;
        bool unstableViewEvidence = false;
        foreach (SheetData sheet in result.sheets)
        {
            foreach (ViewData view in sheet.views)
            {
                AddCountMismatch(view, "annotationCount", view.annotationCount, view.annotations.Count, ref mismatches);
                AddCountMismatch(view, "noteCount", view.noteCount, view.notes.Count, ref mismatches);
                AddCountMismatch(view, "weldSymbolCount", view.weldSymbolCount, view.weldSymbols.Count, ref mismatches);
                AddCountMismatch(view, "displayDimensionCount", view.displayDimensionCount, view.dimensions.Count, ref mismatches);
                AddCountMismatch(view, "tableAnnotationCount", view.tableAnnotationCount, view.tables.Count, ref mismatches);
                view.objectCountStatus = view.objectCountMismatches.Count == 0 ? "MATCH" : "MISMATCH";
                foreach (string mismatch in view.objectCountMismatches)
                    view.diagnostics.Add("DRAWING_OBJECT_COUNT_MISMATCH: " + mismatch);
                if (view.isModelOutOfDate || view.isLightweight ||
                    (!String.IsNullOrEmpty(view.referencedConfiguration) && !view.referenceConfigurationMatches))
                    unstableViewEvidence = true;
            }
        }
        result.status = result.viewCountStatus == "MATCH" && mismatches == 0 && !unstableViewEvidence ?
            "COMPLETE" : "PARTIAL";
    }

    private static void AddCountMismatch(ViewData view, string name, int declared, int actual, ref int total)
    {
        if (declared == actual) return;
        view.objectCountMismatches.Add(name + " declared=" + declared + ", extracted=" + actual + ".");
        total++;
    }

    private static void WriteJson(string path, Result result)
    {
        JavaScriptSerializer serializer = new JavaScriptSerializer();
        serializer.MaxJsonLength = Int32.MaxValue;
        serializer.RecursionLimit = 512;
        string json = serializer.Serialize(result);
        File.WriteAllText(path, json, new UTF8Encoding(false));
    }

    private static int CountViews(Result r) { int n = 0; foreach (SheetData s in r.sheets) n += s.views.Count; return n; }
    private static int CountNotes(Result r) { int n = 0; foreach (SheetData s in r.sheets) foreach (ViewData v in s.views) n += v.notes.Count; return n; }
    private static int CountWelds(Result r) { int n = 0; foreach (SheetData s in r.sheets) foreach (ViewData v in s.views) n += v.weldSymbols.Count; return n; }
    private static int CountDimensions(Result r) { int n = 0; foreach (SheetData s in r.sheets) foreach (ViewData v in s.views) n += v.dimensions.Count; return n; }
    private static int CountTables(Result r) { int n = 0; foreach (SheetData s in r.sheets) foreach (ViewData v in s.views) n += v.tables.Count; return n; }
}
