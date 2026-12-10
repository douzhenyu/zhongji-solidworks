using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

internal static class SolidWorksSpatialAnalyzer
{
    private static readonly Dictionary<string, List<SheetMetalThicknessData>> SheetMetalThicknessCache =
        new Dictionary<string, List<SheetMetalThicknessData>>(StringComparer.OrdinalIgnoreCase);
    private static readonly Dictionary<string, bool> SheetMetalBodyCache =
        new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);

    private sealed class Result
    {
        public string schemaVersion = "solidworks-spatial-derived/2.0";
        public string artifactType = "SOLIDWORKS_SPATIAL_DERIVED";
        public string evidenceLayer = "DERIVED_API_COMPUTATION";
        public string extractorVersion = "3.0-spatial-operation-status-and-rule-coverage";
        public string status = "PARTIAL";
        public string generatedAtUtc;
        public string solidWorksRevision;
        public string sourceDrawing;
        public string sourceSha256;
        public string referenceAssembly;
        public string referenceConfiguration;
        public string referenceView;
        public string coordinateConvention = "assemblyMm: root assembly XYZ; viewMm: reference drawing view X=right, Y=up, Z=view depth";
        public double contactToleranceMm;
        public double detailedDistanceLimitMm;
        public string ruleConfigPath;
        public string ruleConfigSha256;
        public string pairAnalysisStrategy;
        public long potentialLeafPairCount;
        public int configuredCandidatePairCount;
        public int componentCount;
        public int leafComponentCount;
        public List<DrawingViewData> drawingViews = new List<DrawingViewData>();
        public List<ComponentData> components = new List<ComponentData>();
        public List<MateData> mates = new List<MateData>();
        public List<PairRelation> pairRelations = new List<PairRelation>();
        public List<RuleCoverageData> ruleCoverage = new List<RuleCoverageData>();
        public Summary summary = new Summary();
        public List<string> diagnostics = new List<string>();
    }

    private sealed class Summary
    {
        public int analyzedPairs;
        public int exactDistancePairs;
        public int adjacentPairs;
        public int touchingPairs;
        public int interferingPairs;
        public int seamCandidatePairs;
        public int interferenceOkPairs;
        public int interferencePartialPairs;
        public int interferenceFailedPairs;
        public int contactFailedPairs;
        public int seamFailedPairs;
    }

    private sealed class Bounds
    {
        public double minX;
        public double minY;
        public double minZ;
        public double maxX;
        public double maxY;
        public double maxZ;
        public double[] center;
        public double[] size;
    }

    private sealed class ComponentData
    {
        public string id;
        public string occurrenceId;
        public int componentId;
        public string name;
        public string parentId;
        public string path;
        public string referencedConfiguration;
        public int documentType;
        public string materialName;
        public string materialDatabase;
        public int depth;
        public bool leaf;
        public int originalSuppressionState;
        public string originalSuppressionStateName;
        public bool originalLightweight;
        public int currentSuppressionState;
        public string currentSuppressionStateName;
        public bool currentLightweight;
        public bool currentResolved;
        public bool resolvedForGeometry;
        public bool suppressed;
        public bool hidden;
        public bool displayDataOutOfDate;
        public int bodyCount;
        public int faceCount;
        public double[] transformToRoot;
        public string transformEvidenceApi;
        public Bounds assemblyBoundsMm;
        public string assemblyBoundsEvidenceApi;
        public string assemblyBoundsStatus;
        public string geometryExtractionStatus;
        public string geometryFidelity;
        public Bounds viewBoundsMm;
        public bool sheetMetalBodyDetected;
        public string sheetMetalThicknessStatus;
        public List<SheetMetalThicknessData> sheetMetalThicknesses = new List<SheetMetalThicknessData>();
    }

    private sealed class SheetMetalThicknessData
    {
        public string featureName;
        public string featureType;
        public double thicknessMm;
        public string evidenceApi;
    }

    private sealed class MateData
    {
        public string key;
        public int type;
        public string typeName;
        public int alignment;
        public List<MateEntityData> entities = new List<MateEntityData>();
    }

    private sealed class MateEntityData
    {
        public string componentId;
        public string componentOccurrenceId;
        public string componentName;
        public string componentPath;
        public int referenceType;
        public double[] entityParametersAssembly;
    }

    private sealed class AxisRelation
    {
        public string x;
        public string y;
        public string z;
        public double gapXmm;
        public double gapYmm;
        public double gapZmm;
        public double overlapXmm;
        public double overlapYmm;
        public double overlapZmm;
    }

    private sealed class PairRelation
    {
        public string componentA;
        public string componentB;
        public string occurrenceA;
        public string occurrenceB;
        public string nameA;
        public string nameB;
        public List<string> candidateRuleIds = new List<string>();
        public List<string> requiredProcesses = new List<string>();
        public double[] centerDeltaAssemblyMm;
        public double[] centerDeltaViewMm;
        public AxisRelation assemblyAxisRelation;
        public AxisRelation viewAxisRelation;
        public double boundingBoxLowerBoundDistanceMm;
        public object exactMinimumDistanceMm;
        public double[] closestPointAAssemblyMm;
        public double[] closestPointBAssemblyMm;
        public string geometryStatus;
        public bool? adjacent;
        public bool? touching;
        public bool? interfering;
        public string distanceStatus;
        public string distanceMethod;
        public string interferenceStatus;
        public string interferenceMethod;
        public string contactStatus;
        public string seamStatus;
        public string seamReasonCode;
        public int seamSegmentCount;
        public double totalSeamLengthMm;
        public List<ContactFaceData> contactFaces = new List<ContactFaceData>();
        public List<SeamData> seamCandidates = new List<SeamData>();
        public List<string> diagnostics = new List<string>();
    }

    private sealed class ContactFaceData
    {
        public string bodyA;
        public string bodyB;
        public int faceIndexA;
        public int faceIndexB;
        public string surfaceTypeA;
        public string surfaceTypeB;
        public double areaAmm2;
        public double areaBmm2;
        public double[] normalA;
        public double[] normalB;
        public double normalDot;
        public double estimatedOverlapAreaMm2;
        public double coverageOfFaceA;
        public double coverageOfFaceB;
        public string orientation;
        public string overlapMethod;
        public string evidence;
    }

    private sealed class SeamData
    {
        public string bodyA;
        public string bodyB;
        public int edgeIndex;
        public string curveType;
        public double lengthMm;
        public double[] startAssemblyMm;
        public double[] endAssemblyMm;
        public List<SeamProjectionData> viewProjections = new List<SeamProjectionData>();
    }

    private sealed class DrawingViewData
    {
        public string name;
        public string uniqueName;
        public int type;
        public string typeName;
        public string referencedConfiguration;
        public string activeReferencedConfiguration;
        public bool referenceConfigurationMatches;
        public bool isModelOutOfDate;
        public bool isLightweight;
        public double scaleDecimal;
        public double[] positionSheetMm;
        public double[] outlineSheetMm;
        public double[] modelToViewTransform;
    }

    private sealed class SeamProjectionData
    {
        public string viewName;
        public string viewUniqueName;
        public double[] startSheetMm;
        public double[] endSheetMm;
        public double projectedLengthMm;
        public bool startWithinOutline;
        public bool endWithinOutline;
    }

    private sealed class ViewContext
    {
        public IView view;
        public IMathTransform transform;
        public DrawingViewData data;
    }

    private sealed class FaceRef
    {
        public IFace2 face;
        public int index;
    }

    private sealed class EdgeRef
    {
        public IEdge edge;
        public int index;
    }

    private sealed class BodyGeom
    {
        public string name;
        public IBody2 body;
        public List<FaceRef> faces = new List<FaceRef>();
        public List<EdgeRef> edges = new List<EdgeRef>();
    }

    private sealed class ComponentGeom
    {
        public IComponent2 component;
        public ComponentData data;
        public List<BodyGeom> bodies = new List<BodyGeom>();
    }

    private sealed class ComponentState
    {
        public int suppressionState;
        public bool lightweight;
    }

#pragma warning disable 0649 // JSON serializer populates these fields at runtime.
    private sealed class RuleFile
    {
        public ProcessAnalysis processAnalysis;
    }

    private sealed class ProcessAnalysis
    {
        public string strategy;
        public int maxCandidatePairs;
        public bool requiresMetalPair;
        public string[] mechanicalFastenerExclusionPathContains;
        public List<ProcessCandidateRule> candidateGroups = new List<ProcessCandidateRule>();
    }

    private sealed class ProcessCandidateRule
    {
        public string id;
        public string process;
        public string[] componentAPathContains;
        public string[] componentBPathContains;
        public int maxPairs;
    }
#pragma warning restore 0649

    private sealed class CandidatePair
    {
        public ComponentGeom a;
        public ComponentGeom b;
        public HashSet<string> ruleIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        public HashSet<string> processes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    }

    private sealed class RuleCoverageData
    {
        public string ruleId;
        public string process;
        public int leftCandidateCount;
        public int rightCandidateCount;
        public long potentialPairCount;
        public int configuredLimit;
        public int generatedPairCount;
        public string status;
        public string reasonCode;
    }

    [STAThread]
    private static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        if (args.Length < 2 || args.Length > 5)
        {
            Console.Error.WriteLine("Usage: SolidWorksSpatialAnalyzer <input.slddrw> <output.json> [contactToleranceMm] [detailedDistanceLimitMm] [rules.json]");
            return 2;
        }

        string drawingPath = Path.GetFullPath(args[0]);
        string outputPath = Path.GetFullPath(args[1]);
        double contactToleranceMm = args.Length >= 3 ? ParsePositive(args[2], 0.05) : 0.05;
        double detailedDistanceLimitMm = args.Length >= 4 ? ParsePositive(args[3], 25.0) : 25.0;
        string rulesPath = args.Length >= 5 ? Path.GetFullPath(args[4]) : null;
        Directory.CreateDirectory(Path.GetDirectoryName(outputPath));

        Result result = new Result();
        result.generatedAtUtc = DateTime.UtcNow.ToString("o");
        result.sourceDrawing = drawingPath;
        using (SHA256 sha256 = SHA256.Create())
        using (FileStream stream = File.OpenRead(drawingPath))
        {
            result.sourceSha256 = BitConverter.ToString(sha256.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }
        result.contactToleranceMm = contactToleranceMm;
        result.detailedDistanceLimitMm = detailedDistanceLimitMm;
        result.ruleConfigPath = rulesPath;
        result.ruleConfigSha256 = String.IsNullOrEmpty(rulesPath) ? null : FileSha256(rulesPath);
        ProcessAnalysis processAnalysis = ReadProcessAnalysis(rulesPath, result.diagnostics);
        result.pairAnalysisStrategy = processAnalysis == null ? "legacy-all-leaf-pairs" :
            (String.IsNullOrEmpty(processAnalysis.strategy) ? "rules-bounded-candidates" : processAnalysis.strategy);

        ISldWorks app = null;
        IModelDoc2 drawingModel = null;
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
            drawingModel = app.OpenDoc6(drawingPath, (int)swDocumentTypes_e.swDocDRAWING,
                options, "", ref errors, ref warnings);
            if (drawingModel == null)
                throw new InvalidOperationException("Could not open drawing; error=" + errors + ", warning=" + warnings + ".");

            IDrawingDoc drawing = (IDrawingDoc)drawingModel;
            IView referenceView = FindAssemblyView(drawing);
            if (referenceView == null)
                throw new InvalidOperationException("No assembly drawing view was found.");

            IModelDoc2 assemblyModel = referenceView.ReferencedDocument;
            if (assemblyModel == null || assemblyModel.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY)
                throw new InvalidOperationException("The reference view did not return an assembly document.");

            result.referenceView = Safe(delegate { return referenceView.Name; });
            result.referenceAssembly = assemblyModel.GetPathName();
            result.referenceConfiguration = Safe(delegate { return referenceView.ReferencedConfiguration; });
            List<ViewContext> drawingViews = CollectAssemblyViews(drawing, result.referenceAssembly, result);

            IAssemblyDoc assembly = (IAssemblyDoc)assemblyModel;
            IConfiguration priorConfiguration = assemblyModel.ConfigurationManager.ActiveConfiguration;
            string priorConfigurationName = priorConfiguration == null ? null : Safe(delegate { return priorConfiguration.Name; });
            if (!String.IsNullOrEmpty(result.referenceConfiguration) &&
                !String.Equals(priorConfigurationName, result.referenceConfiguration, StringComparison.OrdinalIgnoreCase))
            {
                bool activated = Safe(delegate { return assemblyModel.ShowConfiguration2(result.referenceConfiguration); });
                result.diagnostics.Add("Referenced configuration activation: requested=" + result.referenceConfiguration +
                    ", prior=" + priorConfigurationName + ", success=" + activated + ".");
            }

            IConfiguration configurationBeforeResolve = assemblyModel.ConfigurationManager.ActiveConfiguration;
            IComponent2 rootBeforeResolve = configurationBeforeResolve == null ? null : configurationBeforeResolve.GetRootComponent3(false);
            Dictionary<string, ComponentState> originalStates = new Dictionary<string, ComponentState>(StringComparer.OrdinalIgnoreCase);
            if (rootBeforeResolve != null)
                CaptureComponentStates(rootBeforeResolve, originalStates);

            int resolvedViewCount = 0;
            foreach (ViewContext context in drawingViews)
            {
                if (!Safe(delegate { return context.view.IsLightweight(); })) continue;
                try { context.view.SetLightweightToResolved(); resolvedViewCount++; }
                catch (Exception ex) { result.diagnostics.Add("SetLightweightToResolved " + context.data.name + ": " + ex.Message); }
            }
            result.diagnostics.Add("Lightweight drawing views requested for resolution: " + resolvedViewCount + ".");
            try { assembly.ResolveAllLightWeightComponents(true); }
            catch (Exception ex) { result.diagnostics.Add("ResolveAllLightWeightComponents: " + ex.Message); }

            IConfiguration configuration = assemblyModel.ConfigurationManager.ActiveConfiguration;
            IComponent2 root = configuration.GetRootComponent3(true);
            if (root == null)
                throw new InvalidOperationException("Active configuration returned no root component.");

            IMathTransform viewTransform = Safe(delegate { return referenceView.ModelToViewTransform; });
            Dictionary<string, ComponentGeom> geometry = new Dictionary<string, ComponentGeom>(StringComparer.OrdinalIgnoreCase);
            object[] children = ToRawObjectArray(root.GetChildren());
            foreach (object raw in children)
            {
                IComponent2 child = raw as IComponent2;
                if (child != null)
                    TraverseComponent(child, null, 0, viewTransform, result, geometry, originalStates);
            }

            PopulateAggregateBounds(result.components);
            ReadMates(geometry, result);
            IModeler modeler = Safe(delegate { return app.GetModeler() as IModeler; });
            AnalyzePairs(assemblyModel, modeler, geometry, processAnalysis, result);
            ProjectSeamsToViews(app, drawingViews, result);

            result.status = result.summary.interferenceFailedPairs == 0 &&
                result.summary.interferencePartialPairs == 0 &&
                result.summary.contactFailedPairs == 0 &&
                result.summary.seamFailedPairs == 0 &&
                !result.ruleCoverage.Exists(delegate(RuleCoverageData item) { return item.status != "COVERED"; })
                ? "COMPLETE" : "PARTIAL";

            result.componentCount = result.components.Count;
            foreach (ComponentData c in result.components)
                if (c.leaf && !c.suppressed) result.leafComponentCount++;

            WriteJson(outputPath, result);
            Console.WriteLine("JSON={0}", outputPath);
            Console.WriteLine("Components={0}; leaves={1}; mates={2}; pairs={3}; exact={4}; adjacent={5}; touching={6}; interfering={7}; seams={8}",
                result.componentCount, result.leafComponentCount, result.mates.Count,
                result.summary.analyzedPairs, result.summary.exactDistancePairs,
                result.summary.adjacentPairs, result.summary.touchingPairs,
                result.summary.interferingPairs, result.summary.seamCandidatePairs);
            return 0;
        }
        catch (Exception ex)
        {
            result.diagnostics.Add(ex.ToString());
            try { WriteJson(outputPath, result); } catch { }
            Console.Error.WriteLine(ex.ToString());
            return 1;
        }
        finally
        {
            try { if (drawingModel != null && app != null) app.CloseDoc(drawingModel.GetTitle()); } catch { }
            try { if (app != null) app.ExitApp(); } catch { }
            if (drawingModel != null && Marshal.IsComObject(drawingModel)) Marshal.FinalReleaseComObject(drawingModel);
            if (app != null && Marshal.IsComObject(app)) Marshal.FinalReleaseComObject(app);
        }
    }

    private static IView FindAssemblyView(IDrawingDoc drawing)
    {
        foreach (IView view in AllDrawingViews(drawing))
        {
            try
            {
                IModelDoc2 referenced = view.ReferencedDocument;
                if (referenced != null && referenced.GetType() == (int)swDocumentTypes_e.swDocASSEMBLY)
                    return view;
            }
            catch { }
        }
        return null;
    }

    private static List<ViewContext> CollectAssemblyViews(IDrawingDoc drawing, string assemblyPath, Result result)
    {
        List<ViewContext> contexts = new List<ViewContext>();
        foreach (IView view in AllDrawingViews(drawing))
        {
            try
            {
                IModelDoc2 referenced = view.ReferencedDocument;
                string path = referenced == null ? null : referenced.GetPathName();
                if (referenced != null && referenced.GetType() == (int)swDocumentTypes_e.swDocASSEMBLY &&
                    String.Equals(path, assemblyPath, StringComparison.OrdinalIgnoreCase))
                {
                    IMathTransform transform = view.ModelToViewTransform;
                    DrawingViewData data = new DrawingViewData
                    {
                        name = Safe(delegate { return view.Name; }),
                        uniqueName = Safe(delegate { return view.GetUniqueName(); }),
                        type = Safe(delegate { return view.Type; }),
                        referencedConfiguration = Safe(delegate { return view.ReferencedConfiguration; }),
                        activeReferencedConfiguration = Safe(delegate { return referenced.ConfigurationManager.ActiveConfiguration.Name; }),
                        isModelOutOfDate = Safe(delegate { return view.IsModelOutOfDate(); }),
                        isLightweight = Safe(delegate { return view.IsLightweight(); }),
                        scaleDecimal = Safe(delegate { return view.ScaleDecimal; }),
                        positionSheetMm = ScalePoint(SafeObject(delegate { return view.Position; }), 1000.0),
                        outlineSheetMm = ScaleArray(SafeObject(delegate { return view.GetOutline(); }), 1000.0),
                        modelToViewTransform = TransformArray(transform)
                    };
                    data.referenceConfigurationMatches = String.Equals(data.referencedConfiguration,
                        data.activeReferencedConfiguration, StringComparison.OrdinalIgnoreCase);
                    if (!data.referenceConfigurationMatches || data.isModelOutOfDate || data.isLightweight)
                        result.diagnostics.Add("view " + data.name + ": referencedConfiguration=" + data.referencedConfiguration +
                            ", activeConfiguration=" + data.activeReferencedConfiguration + ", outOfDate=" +
                            data.isModelOutOfDate + ", lightweight=" + data.isLightweight + ".");
                    data.typeName = EnumName(typeof(swDrawingViewTypes_e), data.type);
                    result.drawingViews.Add(data);
                    contexts.Add(new ViewContext { view = view, transform = transform, data = data });
                }
            }
            catch (Exception ex) { result.diagnostics.Add("drawing view projection " + Safe(delegate { return view.Name; }) + ": " + ex.Message); }
        }
        return contexts;
    }

    private static List<IView> AllDrawingViews(IDrawingDoc drawing)
    {
        List<IView> views = new List<IView>();
        try
        {
            foreach (object rawGroup in ToRawObjectArray(drawing.GetViews()))
            {
                foreach (object rawView in ToRawObjectArray(rawGroup))
                {
                    IView view = rawView as IView;
                    if (view != null) views.Add(view);
                }
            }
        }
        catch { }
        if (views.Count > 0) return views;

        IView fallback = drawing.GetFirstView() as IView;
        int guard = 0;
        while (fallback != null && guard++ < 1000)
        {
            views.Add(fallback);
            fallback = Safe(delegate { return fallback.GetNextView() as IView; });
        }
        return views;
    }

    private static void ProjectSeamsToViews(ISldWorks app, List<ViewContext> views, Result result)
    {
        IMathUtility math = Safe(delegate { return app.GetMathUtility() as IMathUtility; });
        if (math == null)
        {
            result.diagnostics.Add("MathUtility unavailable; seam view projections were not generated.");
            return;
        }
        foreach (PairRelation relation in result.pairRelations)
        {
            foreach (SeamData seam in relation.seamCandidates)
            {
                foreach (ViewContext view in views)
                {
                    double[] start = ProjectPoint(math, view.transform, seam.startAssemblyMm);
                    double[] end = ProjectPoint(math, view.transform, seam.endAssemblyMm);
                    if (start == null || end == null) continue;
                    seam.viewProjections.Add(new SeamProjectionData
                    {
                        viewName = view.data.name,
                        viewUniqueName = view.data.uniqueName,
                        startSheetMm = start,
                        endSheetMm = end,
                        projectedLengthMm = Distance(start, end),
                        startWithinOutline = WithinOutline(start, view.data.outlineSheetMm),
                        endWithinOutline = WithinOutline(end, view.data.outlineSheetMm)
                    });
                }
            }
        }
    }

    private static double[] ProjectPoint(IMathUtility math, IMathTransform transform, double[] pointMm)
    {
        if (transform == null || pointMm == null || pointMm.Length < 3) return null;
        try
        {
            IMathPoint point = math.CreatePoint(new double[] { pointMm[0] / 1000.0, pointMm[1] / 1000.0, pointMm[2] / 1000.0 }) as IMathPoint;
            if (point == null) return null;
            IMathPoint projected = point.MultiplyTransform(transform) as IMathPoint;
            return projected == null ? null : ScalePoint(projected.ArrayData, 1000.0);
        }
        catch { return null; }
    }

    private static bool WithinOutline(double[] point, double[] outline)
    {
        return point != null && point.Length >= 2 && outline != null && outline.Length >= 4 &&
               point[0] >= outline[0] && point[0] <= outline[2] &&
               point[1] >= outline[1] && point[1] <= outline[3];
    }

    private static double Distance(double[] a, double[] b)
    {
        if (a == null || b == null || a.Length < 3 || b.Length < 3) return 0;
        double dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
        return Math.Sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static void CaptureComponentStates(IComponent2 root, Dictionary<string, ComponentState> states)
    {
        foreach (object raw in ToRawObjectArray(SafeObject(delegate { return root.GetChildren(); })))
        {
            IComponent2 component = raw as IComponent2;
            if (component == null) continue;
            string id = Safe(delegate { return component.GetSelectByIDString(); });
            if (String.IsNullOrEmpty(id)) id = Safe(delegate { return component.Name2; });
            int suppression = Safe(delegate { return component.GetSuppression2(); });
            states[id] = new ComponentState
            {
                suppressionState = suppression,
                lightweight = IsLightweightState(suppression)
            };
            if (suppression != (int)swComponentSuppressionState_e.swComponentSuppressed)
                CaptureComponentStates(component, states);
        }
    }

    private static void TraverseComponent(IComponent2 component, string parentId, int depth,
        IMathTransform viewTransform, Result result, Dictionary<string, ComponentGeom> geometry,
        Dictionary<string, ComponentState> originalStates)
    {
        ComponentData data = new ComponentData();
        data.name = Safe(delegate { return component.Name2; });
        data.id = Safe(delegate { return component.GetSelectByIDString(); });
        if (String.IsNullOrEmpty(data.id)) data.id = data.name;
        data.parentId = parentId;
        data.componentId = Safe(delegate { return component.GetID(); });
        data.path = Safe(delegate { return component.GetPathName(); });
        data.referencedConfiguration = Safe(delegate { return component.ReferencedConfiguration; });
        data.occurrenceId = StableOccurrenceId(data.path, data.referencedConfiguration, data.name);
        data.depth = depth;
        ComponentState original;
        if (originalStates.TryGetValue(data.id, out original))
        {
            data.originalSuppressionState = original.suppressionState;
            data.originalLightweight = original.lightweight;
        }
        else
        {
            data.originalSuppressionState = Safe(delegate { return component.GetSuppression2(); });
            data.originalLightweight = IsLightweightState(data.originalSuppressionState);
        }
        data.originalSuppressionStateName = EnumName(typeof(swComponentSuppressionState_e), data.originalSuppressionState);
        data.currentSuppressionState = Safe(delegate { return component.GetSuppression2(); });
        data.currentSuppressionStateName = EnumName(typeof(swComponentSuppressionState_e), data.currentSuppressionState);
        data.currentLightweight = IsLightweightState(data.currentSuppressionState);
        data.currentResolved = IsResolvedState(data.currentSuppressionState);
        data.resolvedForGeometry = data.originalLightweight && data.currentResolved;
        data.suppressed = data.currentSuppressionState == (int)swComponentSuppressionState_e.swComponentSuppressed;
        data.hidden = Safe(delegate { return component.IsHidden(true); });
        data.displayDataOutOfDate = Safe(delegate { return component.IsDisplayDataOutOfDate(); }) != 0;

        IMathTransform transform = Safe(delegate { return component.GetTotalTransform(false); });
        data.transformToRoot = TransformArray(transform);
        data.transformEvidenceApi = "IComponent2.GetTotalTransform(false)";
        object[] children = data.suppressed ? new object[0] : ToRawObjectArray(SafeObject(delegate { return component.GetChildren(); }));
        data.leaf = children.Length == 0;
        result.components.Add(data);

        ComponentGeom componentGeom = new ComponentGeom();
        componentGeom.component = component;
        componentGeom.data = data;
        geometry[data.id] = componentGeom;

        if (data.leaf && !data.suppressed)
        {
            try
            {
                IModelDoc2 componentDocument = component.GetModelDoc2() as IModelDoc2;
                if (componentDocument != null)
                {
                    data.documentType = Safe(delegate { return componentDocument.GetType(); });
                    if (data.documentType == (int)swDocumentTypes_e.swDocPART)
                    {
                        string materialDatabase = "";
                        IPartDoc part = componentDocument as IPartDoc;
                        if (part != null)
                        {
                            data.materialName = part.GetMaterialPropertyName2(
                                data.referencedConfiguration ?? "", out materialDatabase);
                            data.materialDatabase = materialDatabase;
                        }
                    }
                }
                data.sheetMetalThicknesses = ReadSheetMetalThicknesses(component, result.diagnostics,
                    out data.sheetMetalBodyDetected);
                data.sheetMetalThicknessStatus = data.sheetMetalBodyDetected ?
                    (data.sheetMetalThicknesses.Count > 0 ? "exact" : "thickness-unavailable") : "not-sheet-metal";
                data.assemblyBoundsMm = BoundsFromBox(SafeObject(delegate { return component.GetBox(false, false); }));
                data.assemblyBoundsEvidenceApi = "IComponent2.GetBox(false,false), assembly coordinates, approximate";
                data.assemblyBoundsStatus = data.assemblyBoundsMm == null ?
                    "unavailable-no-component-box" : "available";
                data.geometryExtractionStatus = data.assemblyBoundsMm == null ? "FAILED" : "APPROXIMATE_ONLY";
                data.geometryFidelity = data.assemblyBoundsMm == null ? "FAILED" : "APPROX_COMPONENT_BOX";
            }
            catch (Exception ex)
            {
                data.geometryExtractionStatus = "FAILED";
                data.geometryFidelity = "FAILED";
                result.diagnostics.Add("geometry " + data.id + ": " + ex.Message);
            }
        }

        foreach (object raw in children)
        {
            IComponent2 child = raw as IComponent2;
            if (child != null)
                TraverseComponent(child, data.id, depth + 1, viewTransform, result, geometry, originalStates);
        }
    }

    private static bool IsLightweightState(int state)
    {
        return state == (int)swComponentSuppressionState_e.swComponentLightweight ||
            state == (int)swComponentSuppressionState_e.swComponentFullyLightweight;
    }

    private static bool IsResolvedState(int state)
    {
        return state == (int)swComponentSuppressionState_e.swComponentResolved ||
            state == (int)swComponentSuppressionState_e.swComponentFullyResolved;
    }

    private static List<SheetMetalThicknessData> ReadSheetMetalThicknesses(
        IComponent2 component, List<string> diagnostics, out bool hasSheetMetalBody)
    {
        hasSheetMetalBody = false;
        string key = Safe(delegate { return component.GetPathName(); }) + "|" +
            Safe(delegate { return component.ReferencedConfiguration; });
        List<SheetMetalThicknessData> cached;
        if (SheetMetalThicknessCache.TryGetValue(key, out cached))
        {
            SheetMetalBodyCache.TryGetValue(key, out hasSheetMetalBody);
            return cached;
        }
        List<SheetMetalThicknessData> values = new List<SheetMetalThicknessData>();
        try
        {
            object bodyInfo = null;
            foreach (object rawBody in ToRawObjectArray(component.GetBodies3((int)swBodyType_e.swSolidBody, out bodyInfo)))
            {
                IBody2 body = rawBody as IBody2;
                if (body != null && Safe(delegate { return body.IsSheetMetal(); })) hasSheetMetalBody = true;
            }
            IFeature feature = Safe(delegate { return component.FirstFeature(); });
            int guard = 0;
            while (feature != null && guard++ < 10000)
            {
                string featureType = Safe(delegate { return feature.GetTypeName2(); });
                ISheetMetalFeatureData sheetMetal = Safe(delegate { return feature.GetDefinition() as ISheetMetalFeatureData; });
                if (sheetMetal != null)
                {
                    double thickness = Safe(delegate { return sheetMetal.Thickness; });
                    if (thickness > 0)
                        values.Add(new SheetMetalThicknessData
                        {
                            featureName = Safe(delegate { return feature.Name; }),
                            featureType = featureType,
                            thicknessMm = thickness * 1000.0,
                            evidenceApi = "IFeature.GetDefinition/ISheetMetalFeatureData.Thickness"
                        });
                }
                feature = Safe(delegate { return feature.GetNextFeature() as IFeature; });
            }
            if (hasSheetMetalBody && values.Count == 0)
                diagnostics.Add("sheet metal " + key + ": IsSheetMetal=true but Thickness unavailable.");
        }
        catch (Exception ex) { diagnostics.Add("sheet metal " + key + ": " + ex.Message); }
        SheetMetalThicknessCache[key] = values;
        SheetMetalBodyCache[key] = hasSheetMetalBody;
        return values;
    }

    private static List<BodyGeom> GetTransformedBodies(IComponent2 component, IMathTransform transform)
    {
        List<BodyGeom> result = new List<BodyGeom>();
        object bodyInfo = null;
        object rawBodies = component.GetBodies3((int)swBodyType_e.swSolidBody, out bodyInfo);
        int bodyIndex = 0;
        foreach (object raw in ToRawObjectArray(rawBodies))
        {
            IBody2 original = raw as IBody2;
            if (original == null) continue;
            IBody2 copy = original.Copy() as IBody2;
            if (copy == null) continue;
            if (transform != null && !copy.ApplyTransform((MathTransform)transform))
                throw new InvalidOperationException("ApplyTransform failed for body " + bodyIndex + ".");
            BodyGeom body = CreateBodyGeom(copy, Safe(delegate { return original.Name; }), bodyIndex++);
            result.Add(body);
        }
        return result;
    }

    private static List<BodyGeom> CopyAndTransformBodies(List<BodyGeom> source, IMathTransform transform)
    {
        List<BodyGeom> result = new List<BodyGeom>();
        int index = 0;
        foreach (BodyGeom original in source)
        {
            IBody2 copy = original.body.Copy() as IBody2;
            if (copy == null) continue;
            if (!copy.ApplyTransform((MathTransform)transform))
                throw new InvalidOperationException("View ApplyTransform failed for body " + original.name + ".");
            result.Add(CreateBodyGeom(copy, original.name, index++));
        }
        return result;
    }

    private static BodyGeom CreateBodyGeom(IBody2 body, string name, int bodyIndex)
    {
        BodyGeom result = new BodyGeom();
        result.body = body;
        result.name = String.IsNullOrEmpty(name) ? "Body" + bodyIndex : name;
        int faceIndex = 0;
        foreach (object rawFace in ToRawObjectArray(body.GetFaces()))
        {
            IFace2 face = rawFace as IFace2;
            if (face != null) result.faces.Add(new FaceRef { face = face, index = faceIndex++ });
        }
        int edgeIndex = 0;
        foreach (object rawEdge in ToRawObjectArray(body.GetEdges()))
        {
            IEdge edge = rawEdge as IEdge;
            if (edge != null) result.edges.Add(new EdgeRef { edge = edge, index = edgeIndex++ });
        }
        return result;
    }

    private static Bounds ComputeBounds(List<BodyGeom> bodies)
    {
        if (bodies == null || bodies.Count == 0) return null;
        Bounds result = null;
        foreach (BodyGeom body in bodies)
        {
            Bounds current = ExactBodyBounds(body.body);
            result = Union(result, current);
        }
        CompleteBounds(result);
        return result;
    }

    private static Bounds ExactBodyBounds(IBody2 body)
    {
        double maxX = 0, maxXPY = 0, maxXPZ = 0;
        double minX = 0, minXPY = 0, minXPZ = 0;
        double maxY = 0, maxYPX = 0, maxYPZ = 0;
        double minY = 0, minYPX = 0, minYPZ = 0;
        double maxZ = 0, maxZPX = 0, maxZPY = 0;
        double minZ = 0, minZPX = 0, minZPY = 0;
        if (!body.GetExtremePoint(1, 0, 0, out maxX, out maxXPY, out maxXPZ) ||
            !body.GetExtremePoint(-1, 0, 0, out minX, out minXPY, out minXPZ) ||
            !body.GetExtremePoint(0, 1, 0, out maxYPX, out maxY, out maxYPZ) ||
            !body.GetExtremePoint(0, -1, 0, out minYPX, out minY, out minYPZ) ||
            !body.GetExtremePoint(0, 0, 1, out maxZPX, out maxZPY, out maxZ) ||
            !body.GetExtremePoint(0, 0, -1, out minZPX, out minZPY, out minZ))
            throw new InvalidOperationException("GetExtremePoint failed.");
        Bounds b = new Bounds { minX = minX, minY = minY, minZ = minZ, maxX = maxX, maxY = maxY, maxZ = maxZ };
        CompleteBounds(b);
        return b;
    }

    private static void PopulateAggregateBounds(List<ComponentData> components)
    {
        for (int i = components.Count - 1; i >= 0; i--)
        {
            ComponentData parent = components[i];
            if (parent.leaf) continue;
            Bounds assemblyBounds = null;
            Bounds viewBounds = null;
            foreach (ComponentData child in components)
            {
                if (!String.Equals(child.parentId, parent.id, StringComparison.OrdinalIgnoreCase)) continue;
                assemblyBounds = Union(assemblyBounds, FromMillimeterBounds(child.assemblyBoundsMm));
                viewBounds = Union(viewBounds, FromMillimeterBounds(child.viewBoundsMm));
            }
            parent.assemblyBoundsMm = ToMillimeterBounds(assemblyBounds);
            parent.viewBoundsMm = ToMillimeterBounds(viewBounds);
            parent.assemblyBoundsStatus = parent.assemblyBoundsMm == null ?
                "unavailable-no-child-bounds" : "available-from-child-union";
            parent.geometryExtractionStatus = parent.assemblyBoundsMm == null ? "FAILED" : "DERIVED_FROM_CHILDREN";
            parent.geometryFidelity = parent.assemblyBoundsMm == null ? "FAILED" : "DERIVED_CHILD_UNION";
        }
    }

    private static void ReadMates(Dictionary<string, ComponentGeom> geometry, Result result)
    {
        Dictionary<string, MateData> unique = new Dictionary<string, MateData>(StringComparer.OrdinalIgnoreCase);
        foreach (ComponentGeom cg in geometry.Values)
        {
            if (!cg.data.leaf || cg.data.suppressed) continue;
            object rawMates = null;
            try { rawMates = cg.component.GetMates(); }
            catch (Exception ex) { result.diagnostics.Add("mates " + cg.data.id + ": " + ex.Message); continue; }
            foreach (object raw in ToRawObjectArray(rawMates))
            {
                IMate2 mate = raw as IMate2;
                if (mate == null) continue;
                MateData md = new MateData();
                md.type = Safe(delegate { return mate.Type; });
                md.typeName = EnumName(typeof(swMateType_e), md.type);
                md.alignment = Safe(delegate { return mate.Alignment; });
                int count = Safe(delegate { return mate.GetMateEntityCount(); });
                for (int i = 0; i < count; i++)
                {
                    IMateEntity2 entity = Safe(delegate { return mate.MateEntity(i); });
                    if (entity == null) continue;
                    IComponent2 refComponent = Safe(delegate { return entity.ReferenceComponent; });
                    MateEntityData ed = new MateEntityData();
                    if (refComponent != null)
                    {
                        ed.componentId = Safe(delegate { return refComponent.GetSelectByIDString(); });
                        ed.componentOccurrenceId = StableOccurrenceId(
                            Safe(delegate { return refComponent.GetPathName(); }),
                            Safe(delegate { return refComponent.ReferencedConfiguration; }),
                            Safe(delegate { return refComponent.Name2; }));
                        ed.componentName = Safe(delegate { return refComponent.Name2; });
                        ed.componentPath = Safe(delegate { return refComponent.GetPathName(); });
                    }
                    ed.referenceType = Safe(delegate { return entity.ReferenceType2; });
                    ed.entityParametersAssembly = ToDoubleArray(SafeObject(delegate { return entity.EntityParams; }));
                    md.entities.Add(ed);
                }
                List<string> names = new List<string>();
                foreach (MateEntityData ed in md.entities) names.Add(ed.componentId ?? ed.componentName ?? "?");
                names.Sort(StringComparer.OrdinalIgnoreCase);
                md.key = md.typeName + "|" + String.Join("|", names.ToArray());
                if (!unique.ContainsKey(md.key)) unique.Add(md.key, md);
            }
        }
        result.mates.AddRange(unique.Values);
        result.mates.Sort(delegate(MateData a, MateData b) { return String.Compare(a.key, b.key, StringComparison.OrdinalIgnoreCase); });
    }

    private static void AnalyzePairs(IModelDoc2 assemblyModel, IModeler modeler, Dictionary<string, ComponentGeom> geometry,
        ProcessAnalysis processAnalysis, Result result)
    {
        List<ComponentGeom> leaves = new List<ComponentGeom>();
        foreach (ComponentGeom cg in geometry.Values)
            if (cg.data.leaf && !cg.data.suppressed && cg.data.assemblyBoundsMm != null)
                leaves.Add(cg);
        leaves.Sort(delegate(ComponentGeom a, ComponentGeom b) { return String.Compare(a.data.id, b.data.id, StringComparison.OrdinalIgnoreCase); });
        result.potentialLeafPairCount = ((long)leaves.Count * (leaves.Count - 1)) / 2;

        List<CandidatePair> pairs = processAnalysis == null ? BuildLegacyPairs(leaves) :
            BuildConfiguredPairs(leaves, processAnalysis, result);
        if (processAnalysis != null &&
            (processAnalysis.candidateGroups == null || processAnalysis.candidateGroups.Count == 0))
            result.ruleCoverage.Add(new RuleCoverageData
            {
                ruleId = "__RULESET__",
                process = null,
                leftCandidateCount = leaves.Count,
                rightCandidateCount = leaves.Count,
                potentialPairCount = result.potentialLeafPairCount,
                configuredLimit = processAnalysis.maxCandidatePairs,
                generatedPairCount = 0,
                status = "NOT_COVERED",
                reasonCode = "NO_CANDIDATE_GROUPS_CONFIGURED"
            });
        result.configuredCandidatePairCount = pairs.Count;

        double contactTol = result.contactToleranceMm;
        foreach (CandidatePair pair in pairs)
        {
            PairRelation relation = CreateBaseRelation(pair.a.data, pair.b.data, contactTol);
            relation.candidateRuleIds.AddRange(pair.ruleIds);
            relation.requiredProcesses.AddRange(pair.processes);
            result.summary.analyzedPairs++;

            if (relation.boundingBoxLowerBoundDistanceMm <= result.detailedDistanceLimitMm)
            {
                EnsureExactGeometry(pair.a, result);
                EnsureExactGeometry(pair.b, result);
                AnalyzeExactGeometry(assemblyModel, modeler, pair.a, pair.b, relation, result.contactToleranceMm);
                result.summary.exactDistancePairs++;
                if (relation.adjacent == true) result.summary.adjacentPairs++;
                if (relation.touching == true) result.summary.touchingPairs++;
                if (relation.interfering == true) result.summary.interferingPairs++;
                if (relation.interferenceStatus == "OK") result.summary.interferenceOkPairs++;
                else if (relation.interferenceStatus == "PARTIAL") result.summary.interferencePartialPairs++;
                else if (relation.interferenceStatus == "FAILED") result.summary.interferenceFailedPairs++;
                if (relation.contactStatus == "FAILED") result.summary.contactFailedPairs++;
                if (relation.seamStatus == "FAILED") result.summary.seamFailedPairs++;
                if (relation.seamCandidates.Count > 0) result.summary.seamCandidatePairs++;
            }
            else
            {
                relation.geometryStatus = "broad-phase-only";
                relation.distanceStatus = "BROAD_PHASE_ONLY";
                relation.distanceMethod = "AXIS_ALIGNED_BOUNDING_BOX";
                relation.interferenceStatus = "NOT_REQUESTED";
                relation.contactStatus = "NOT_REQUESTED";
                relation.seamStatus = "NOT_APPLICABLE";
                relation.seamReasonCode = "OUTSIDE_DETAILED_DISTANCE_LIMIT";
            }
            result.pairRelations.Add(relation);
        }
    }

    private static void EnsureExactGeometry(ComponentGeom component, Result result)
    {
        if (component.bodies.Count > 0) return;
        try
        {
            IMathTransform transform = Safe(delegate { return component.component.GetTotalTransform(false); });
            component.bodies = GetTransformedBodies(component.component, transform);
            component.data.bodyCount = component.bodies.Count;
            component.data.faceCount = 0;
            foreach (BodyGeom body in component.bodies) component.data.faceCount += body.faces.Count;
            Bounds exact = ComputeBounds(component.bodies);
            if (exact != null)
            {
                component.data.assemblyBoundsMm = ToMillimeterBounds(exact);
                component.data.assemblyBoundsEvidenceApi =
                    "IComponent2.GetBodies3 + IBody2.Copy/ApplyTransform + GetExtremePoint, exact candidate geometry";
                component.data.assemblyBoundsStatus = "available-exact-brep";
                component.data.geometryExtractionStatus = "COMPLETE";
                component.data.geometryFidelity = "EXACT_BREP";
            }
            else
            {
                component.data.geometryExtractionStatus = "FAILED_NO_BODIES";
                component.data.geometryFidelity = "FAILED";
            }
        }
        catch (Exception ex)
        {
            component.data.geometryExtractionStatus = "FAILED";
            component.data.geometryFidelity = "FAILED";
            result.diagnostics.Add("exact candidate geometry " + component.data.id + ": " + ex.Message);
        }
    }

    private static List<CandidatePair> BuildLegacyPairs(List<ComponentGeom> leaves)
    {
        List<CandidatePair> result = new List<CandidatePair>();
        for (int i = 0; i < leaves.Count; i++)
            for (int j = i + 1; j < leaves.Count; j++)
                result.Add(new CandidatePair { a = leaves[i], b = leaves[j] });
        return result;
    }

    private static List<CandidatePair> BuildConfiguredPairs(List<ComponentGeom> leaves,
        ProcessAnalysis config, Result result)
    {
        Dictionary<string, CandidatePair> unique = new Dictionary<string, CandidatePair>(StringComparer.OrdinalIgnoreCase);
        int globalLimit = config.maxCandidatePairs > 0 ? config.maxCandidatePairs : 500;
        foreach (ProcessCandidateRule rule in config.candidateGroups)
        {
            List<ComponentGeom> left = MatchComponents(leaves, rule.componentAPathContains,
                config.mechanicalFastenerExclusionPathContains);
            List<ComponentGeom> right = MatchComponents(leaves, rule.componentBPathContains,
                config.mechanicalFastenerExclusionPathContains);
            int ruleLimit = rule.maxPairs > 0 ? rule.maxPairs : globalLimit;
            int addedForRule = 0;
            int associatedForRule = 0;
            foreach (ComponentGeom a in left)
            {
                foreach (ComponentGeom b in right)
                {
                    if (Object.ReferenceEquals(a, b)) continue;
                    string first = String.Compare(a.data.id, b.data.id, StringComparison.OrdinalIgnoreCase) <= 0 ? a.data.id : b.data.id;
                    string second = String.Equals(first, a.data.id, StringComparison.OrdinalIgnoreCase) ? b.data.id : a.data.id;
                    string key = first + "||" + second;
                    CandidatePair pair;
                    if (!unique.TryGetValue(key, out pair))
                    {
                        pair = String.Equals(first, a.data.id, StringComparison.OrdinalIgnoreCase) ?
                            new CandidatePair { a = a, b = b } : new CandidatePair { a = b, b = a };
                        unique[key] = pair;
                        addedForRule++;
                    }
                    if (!String.IsNullOrEmpty(rule.id) && pair.ruleIds.Add(rule.id)) associatedForRule++;
                    if (!String.IsNullOrEmpty(rule.process)) pair.processes.Add(rule.process);
                    if (associatedForRule >= ruleLimit || unique.Count >= globalLimit) break;
                }
                if (associatedForRule >= ruleLimit || unique.Count >= globalLimit) break;
            }
            result.diagnostics.Add("candidate rule " + rule.id + ": left=" + left.Count + ", right=" +
                right.Count + ", added=" + addedForRule + ".");
            result.ruleCoverage.Add(new RuleCoverageData
            {
                ruleId = rule.id,
                process = rule.process,
                leftCandidateCount = left.Count,
                rightCandidateCount = right.Count,
                potentialPairCount = (long)left.Count * right.Count,
                configuredLimit = ruleLimit,
                generatedPairCount = associatedForRule,
                status = associatedForRule > 0 ? "COVERED" : "NOT_COVERED",
                reasonCode = associatedForRule > 0 ? null :
                    (left.Count == 0 ? "NO_COMPONENT_A_MATCH" :
                    (right.Count == 0 ? "NO_COMPONENT_B_MATCH" : "NO_DISTINCT_PAIR"))
            });
            if (unique.Count >= globalLimit)
            {
                result.diagnostics.Add("Configured candidate-pair limit reached: " + globalLimit + ".");
                break;
            }
        }
        List<CandidatePair> pairs = new List<CandidatePair>(unique.Values);
        pairs.Sort(delegate(CandidatePair a, CandidatePair b)
        {
            return String.Compare(a.a.data.id + "|" + a.b.data.id,
                b.a.data.id + "|" + b.b.data.id, StringComparison.OrdinalIgnoreCase);
        });
        return pairs;
    }

    private static List<ComponentGeom> MatchComponents(List<ComponentGeom> leaves, string[] selectors, string[] exclusions)
    {
        List<ComponentGeom> result = new List<ComponentGeom>();
        if (selectors == null || selectors.Length == 0) return result;
        foreach (ComponentGeom component in leaves)
        {
            string searchable = (component.data.id ?? "") + "|" + (component.data.name ?? "") + "|" +
                (component.data.path ?? "");
            bool excluded = false;
            if (exclusions != null)
                foreach (string exclusion in exclusions)
                    if (!String.IsNullOrEmpty(exclusion) && searchable.IndexOf(exclusion, StringComparison.OrdinalIgnoreCase) >= 0)
                    { excluded = true; break; }
            if (excluded) continue;
            foreach (string selector in selectors)
            {
                if (!String.IsNullOrEmpty(selector) && searchable.IndexOf(selector, StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    result.Add(component);
                    break;
                }
            }
        }
        return result;
    }

    private static PairRelation CreateBaseRelation(ComponentData a, ComponentData b, double toleranceMm)
    {
        PairRelation r = new PairRelation();
        r.componentA = a.id;
        r.componentB = b.id;
        r.occurrenceA = a.occurrenceId;
        r.occurrenceB = b.occurrenceId;
        r.nameA = a.name;
        r.nameB = b.name;
        r.centerDeltaAssemblyMm = Delta(a.assemblyBoundsMm.center, b.assemblyBoundsMm.center);
        r.centerDeltaViewMm = a.viewBoundsMm != null && b.viewBoundsMm != null ? Delta(a.viewBoundsMm.center, b.viewBoundsMm.center) : null;
        r.assemblyAxisRelation = GetAxisRelation(a.assemblyBoundsMm, b.assemblyBoundsMm, toleranceMm);
        r.viewAxisRelation = a.viewBoundsMm != null && b.viewBoundsMm != null ? GetAxisRelation(a.viewBoundsMm, b.viewBoundsMm, toleranceMm) : null;
        r.boundingBoxLowerBoundDistanceMm = BoxDistance(a.assemblyBoundsMm, b.assemblyBoundsMm);
        return r;
    }

    private static void AnalyzeExactGeometry(IModelDoc2 assemblyModel, IModeler modeler,
        ComponentGeom a, ComponentGeom b, PairRelation relation, double contactToleranceMm)
    {
        double best = Double.MaxValue;
        bool anyDistance = false;
        bool anyCoincident = false;
        bool anyInterference = false;
        bool measureIntersectionOrContact = false;
        bool distanceCallFailed = false;
        int interferenceBodyPairs = 0;
        int interferenceCallSucceeded = 0;
        int interferenceCallFailed = 0;

        try
        {
            object closestA;
            object closestB;
            double closest = assemblyModel.ClosestDistance(a.component, b.component, out closestA, out closestB);
            if (closest >= 0 && !Double.IsNaN(closest) && !Double.IsInfinity(closest))
            {
                best = closest;
                anyDistance = true;
                relation.closestPointAAssemblyMm = ScalePoint(closestA, 1000.0);
                relation.closestPointBAssemblyMm = ScalePoint(closestB, 1000.0);
            }

            IMeasure measure = assemblyModel.Extension.CreateMeasure();
            bool calculated = !anyDistance && measure != null && measure.Calculate(new object[] { a.component, b.component });
            if (!calculated && measure != null)
            {
                assemblyModel.ClearSelection2(true);
                bool selectedA = a.component.Select4(false, null, false);
                bool selectedB = b.component.Select4(true, null, false);
                calculated = selectedA && selectedB && measure.Calculate(null);
                assemblyModel.ClearSelection2(true);
            }
            if (!anyDistance && calculated)
            {
                double measured = measure.Distance;
                if (measured >= 0 && !Double.IsNaN(measured) && !Double.IsInfinity(measured))
                {
                    best = measured;
                    anyDistance = true;
                }
                measureIntersectionOrContact = Safe(delegate { return measure.IsIntersect; });
            }
        }
        catch (Exception ex)
        {
            distanceCallFailed = true;
            relation.diagnostics.Add("component measure: " + ex.Message);
        }

        relation.distanceStatus = anyDistance || measureIntersectionOrContact ? "OK" :
            (distanceCallFailed ? "FAILED" : "UNAVAILABLE");
        relation.distanceMethod = anyDistance ? "IModelDoc2.ClosestDistance/IMeasure" :
            (measureIntersectionOrContact ? "IMeasure.IsIntersect" : null);

        foreach (BodyGeom bodyA in a.bodies)
        {
            foreach (BodyGeom bodyB in b.bodies)
            {
                interferenceBodyPairs++;
                object trueFacesA, trueFacesB, trueBodies;
                object falseFacesA, falseFacesB, falseBodies;
                bool trueOk = false;
                bool falseOk = false;
                try
                {
                    if (modeler == null)
                        throw new InvalidOperationException("ISldWorks.GetModeler returned null.");
                    trueOk = modeler.CheckInterferenceBetweenTwoBodies(bodyA.body, bodyB.body, true,
                        out trueFacesA, out trueFacesB, out trueBodies);
                    falseOk = modeler.CheckInterferenceBetweenTwoBodies(bodyA.body, bodyB.body, false,
                        out falseFacesA, out falseFacesB, out falseBodies);
                    interferenceCallSucceeded++;
                }
                catch (Exception ex)
                {
                    interferenceCallFailed++;
                    relation.diagnostics.Add("interference " + bodyA.name + "/" + bodyB.name + ": " + ex.Message);
                    continue;
                }

                object[] coincidentA = trueOk ? ToRawObjectArray(trueFacesA) : new object[0];
                object[] coincidentB = trueOk ? ToRawObjectArray(trueFacesB) : new object[0];
                object[] penetratingA = falseOk ? ToRawObjectArray(falseFacesA) : new object[0];
                object[] penetratingB = falseOk ? ToRawObjectArray(falseFacesB) : new object[0];
                bool bodyInterference = penetratingA.Length > 0 || penetratingB.Length > 0 ||
                                        (falseOk && ToRawObjectArray(falseBodies).Length > 0);
                bool bodyCoincident = coincidentA.Length > 0 || coincidentB.Length > 0;
                anyInterference = anyInterference || bodyInterference;
                anyCoincident = anyCoincident || bodyCoincident;

                if (bodyCoincident)
                    AddContactFaces(bodyA, bodyB, coincidentA, coincidentB, relation.contactFaces);

                if ((bodyInterference || bodyCoincident) && relation.seamCandidates.Count == 0)
                    AddSeamCandidates(bodyA, bodyB, relation);
            }
        }

        relation.interferenceMethod = "ISldWorks.GetModeler/IModeler.CheckInterferenceBetweenTwoBodies";
        relation.interferenceStatus = interferenceBodyPairs == 0 ? "FAILED" :
            (interferenceCallSucceeded == 0 ? "FAILED" :
            (interferenceCallFailed > 0 ? "PARTIAL" : "OK"));

        if (anyDistance)
        {
            relation.exactMinimumDistanceMm = best * 1000.0;
            relation.adjacent = anyInterference || measureIntersectionOrContact || best * 1000.0 <= 1.0 + contactToleranceMm;
        }
        else if (anyInterference || measureIntersectionOrContact)
        {
            relation.exactMinimumDistanceMm = 0.0;
            relation.adjacent = true;
        }
        relation.interfering = anyInterference ? (bool?)true :
            (relation.interferenceStatus == "OK" ? (bool?)false : null);
        bool positiveTouching = !anyInterference &&
            (measureIntersectionOrContact || anyCoincident || (anyDistance && best * 1000.0 <= contactToleranceMm));
        relation.touching = positiveTouching ? (bool?)true :
            (relation.distanceStatus == "OK" && relation.interferenceStatus == "OK" ? (bool?)false : null);
        relation.geometryStatus = anyInterference ? "exact-penetration" :
            (measureIntersectionOrContact ? "exact-intersection-or-contact" :
            (anyDistance ? "exact-component-measure" : "exact-distance-unavailable"));

        if (relation.adjacent == true)
        {
            try
            {
                AddGeometricContactAndSeamEvidence(a, b, relation, contactToleranceMm);
                relation.contactStatus = "OK";
                relation.seamStatus = "OK";
                relation.seamReasonCode = relation.seamCandidates.Count > 0 ? null : "NO_QUALIFYING_SEAM_GEOMETRY";
            }
            catch (Exception ex)
            {
                relation.contactStatus = "FAILED";
                relation.seamStatus = "FAILED";
                relation.seamReasonCode = "GEOMETRY_COMPUTATION_FAILED";
                relation.diagnostics.Add("contact/seam geometry: " + ex.Message);
            }
        }
        else
        {
            relation.contactStatus = relation.adjacent == false ? "NOT_APPLICABLE" : "FAILED";
            relation.seamStatus = relation.adjacent == false ? "NOT_APPLICABLE" : "FAILED";
            relation.seamReasonCode = relation.adjacent == false ? "PAIR_NOT_ADJACENT" : "ADJACENCY_UNRESOLVED";
        }
        relation.seamSegmentCount = relation.seamCandidates.Count;
        foreach (SeamData seam in relation.seamCandidates) relation.totalSeamLengthMm += seam.lengthMm;
    }

    private static void AddGeometricContactAndSeamEvidence(ComponentGeom a, ComponentGeom b,
        PairRelation relation, double toleranceMm)
    {
        HashSet<string> seamKeys = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (BodyGeom bodyA in a.bodies)
        {
            foreach (BodyGeom bodyB in b.bodies)
            {
                AddPlanarFaceContacts(bodyA, bodyB, relation.contactFaces, toleranceMm);
                AddTransformedEdgeFaceSeams(bodyA, bodyB, true, relation.seamCandidates, seamKeys, toleranceMm);
                AddTransformedEdgeFaceSeams(bodyB, bodyA, false, relation.seamCandidates, seamKeys, toleranceMm);
            }
        }
    }

    private static void AddPlanarFaceContacts(BodyGeom bodyA, BodyGeom bodyB,
        List<ContactFaceData> target, double toleranceMm)
    {
        foreach (FaceRef faceA in bodyA.faces)
        {
            double[] normalA = FaceNormal(faceA.face);
            if (normalA == null) continue;
            double[] boxA = ToDoubleArray(SafeObject(delegate { return faceA.face.GetBox(); }));
            if (boxA.Length < 6) continue;
            foreach (FaceRef faceB in bodyB.faces)
            {
                double[] normalB = FaceNormal(faceB.face);
                if (normalB == null || Math.Abs(Dot(normalA, normalB)) < 0.9999) continue;
                double[] boxB = ToDoubleArray(SafeObject(delegate { return faceB.face.GetBox(); }));
                if (boxB.Length < 6 || RawBoxDistanceMm(boxA, boxB) > toleranceMm) continue;

                IFace2 sample = faceA.face.GetArea() <= faceB.face.GetArea() ? faceA.face : faceB.face;
                IFace2 targetFace = Object.ReferenceEquals(sample, faceA.face) ? faceB.face : faceA.face;
                if (!AllFaceVerticesOnFace(sample, targetFace, toleranceMm)) continue;
                double areaA = faceA.face.GetArea() * 1000000.0;
                double areaB = faceB.face.GetArea() * 1000000.0;
                double overlap = Math.Min(areaA, areaB);
                target.Add(new ContactFaceData
                {
                    bodyA = bodyA.name,
                    bodyB = bodyB.name,
                    faceIndexA = faceA.index,
                    faceIndexB = faceB.index,
                    surfaceTypeA = "Plane",
                    surfaceTypeB = "Plane",
                    areaAmm2 = areaA,
                    areaBmm2 = areaB,
                    normalA = normalA,
                    normalB = normalB,
                    normalDot = Dot(normalA, normalB),
                    estimatedOverlapAreaMm2 = overlap,
                    coverageOfFaceA = areaA > 0 ? overlap / areaA : 0,
                    coverageOfFaceB = areaB > 0 ? overlap / areaB : 0,
                    orientation = Dot(normalA, normalB) < 0 ? "OPPOSING" : "SAME_DIRECTION",
                    overlapMethod = "CONTAINED_COPLANAR_FACE_MIN_AREA",
                    evidence = "transformed-brep-coplanar-contained-face"
                });
            }
        }
    }

    private static bool AllFaceVerticesOnFace(IFace2 sampleFace, IFace2 targetFace, double toleranceMm)
    {
        HashSet<string> points = new HashSet<string>();
        int checkedPoints = 0;
        foreach (object rawEdge in ToRawObjectArray(sampleFace.GetEdges()))
        {
            IEdge edge = rawEdge as IEdge;
            if (edge == null) continue;
            foreach (IVertex vertex in new IVertex[] { edge.GetStartVertex() as IVertex, edge.GetEndVertex() as IVertex })
            {
                if (vertex == null) continue;
                double[] point = ToDoubleArray(vertex.GetPoint());
                if (point.Length < 3) continue;
                string key = Math.Round(point[0], 9) + "|" + Math.Round(point[1], 9) + "|" + Math.Round(point[2], 9);
                if (!points.Add(key)) continue;
                checkedPoints++;
                if (PointToFaceDistanceMm(point, targetFace) > toleranceMm) return false;
            }
        }
        return checkedPoints >= 3;
    }

    private static void AddTransformedEdgeFaceSeams(BodyGeom edgeBody, BodyGeom faceBody,
        bool edgeBelongsToA, List<SeamData> target, HashSet<string> keys, double toleranceMm)
    {
        foreach (EdgeRef edgeRef in edgeBody.edges)
        {
            ICurve curve = Safe(delegate { return edgeRef.edge.GetCurve() as ICurve; });
            ICurveParamData param = Safe(delegate { return edgeRef.edge.GetCurveParams3(); });
            if (curve == null || param == null || !Safe(delegate { return curve.IsLine(); })) continue;
            IVertex startVertex = edgeRef.edge.GetStartVertex() as IVertex;
            IVertex endVertex = edgeRef.edge.GetEndVertex() as IVertex;
            if (startVertex == null || endVertex == null) continue;
            double[] start = ToDoubleArray(startVertex.GetPoint());
            double[] end = ToDoubleArray(endVertex.GetPoint());
            if (start.Length < 3 || end.Length < 3) continue;
            double[] edgeBox = new double[] {
                Math.Min(start[0], end[0]), Math.Min(start[1], end[1]), Math.Min(start[2], end[2]),
                Math.Max(start[0], end[0]), Math.Max(start[1], end[1]), Math.Max(start[2], end[2]) };

            foreach (FaceRef faceRef in faceBody.faces)
            {
                double[] faceBox = ToDoubleArray(SafeObject(delegate { return faceRef.face.GetBox(); }));
                if (faceBox.Length < 6 || RawBoxDistanceMm(edgeBox, faceBox) > toleranceMm) continue;
                if (PointToFaceDistanceMm(start, faceRef.face) > toleranceMm ||
                    PointToFaceDistanceMm(end, faceRef.face) > toleranceMm) continue;

                double[] startMm = ScalePoint(start, 1000.0);
                double[] endMm = ScalePoint(end, 1000.0);
                string key = SegmentKey(startMm, endMm, 0.01);
                if (!keys.Add(key)) continue;
                double length = curve.GetLength3(param.UMinValue, param.UMaxValue);
                if (length * 1000.0 < 0.1) continue;
                target.Add(new SeamData
                {
                    bodyA = edgeBelongsToA ? edgeBody.name : faceBody.name,
                    bodyB = edgeBelongsToA ? faceBody.name : edgeBody.name,
                    edgeIndex = edgeRef.index,
                    curveType = EnumName(typeof(swCurveTypes_e), param.CurveType),
                    lengthMm = length * 1000.0,
                    startAssemblyMm = startMm,
                    endAssemblyMm = endMm
                });
            }
        }
    }

    private static double PointToFaceDistanceMm(double[] point, IFace2 face)
    {
        try
        {
            double[] closest = ToDoubleArray(face.GetClosestPointOn(point[0], point[1], point[2]));
            if (closest.Length < 3) return Double.MaxValue;
            double dx = point[0] - closest[0];
            double dy = point[1] - closest[1];
            double dz = point[2] - closest[2];
            return Math.Sqrt(dx * dx + dy * dy + dz * dz) * 1000.0;
        }
        catch { return Double.MaxValue; }
    }

    private static double RawBoxDistanceMm(double[] a, double[] b)
    {
        double dx = Math.Max(0, Math.Max(b[0] - a[3], a[0] - b[3]));
        double dy = Math.Max(0, Math.Max(b[1] - a[4], a[1] - b[4]));
        double dz = Math.Max(0, Math.Max(b[2] - a[5], a[2] - b[5]));
        return Math.Sqrt(dx * dx + dy * dy + dz * dz) * 1000.0;
    }

    private static string SegmentKey(double[] start, double[] end, double resolutionMm)
    {
        string a = PointKey(start, resolutionMm);
        string b = PointKey(end, resolutionMm);
        return String.CompareOrdinal(a, b) <= 0 ? a + "|" + b : b + "|" + a;
    }

    private static string PointKey(double[] point, double resolutionMm)
    {
        if (point == null || point.Length < 3) return "?";
        return Math.Round(point[0] / resolutionMm) + "," +
               Math.Round(point[1] / resolutionMm) + "," +
               Math.Round(point[2] / resolutionMm);
    }

    private static void AddContactFaces(BodyGeom bodyA, BodyGeom bodyB, object[] facesA, object[] facesB, List<ContactFaceData> target)
    {
        int count = Math.Min(facesA.Length, facesB.Length);
        for (int i = 0; i < count; i++)
        {
            IFace2 a = facesA[i] as IFace2;
            IFace2 b = facesB[i] as IFace2;
            if (a == null || b == null) continue;
            double[] normalA = FaceNormal(a);
            double[] normalB = FaceNormal(b);
            double areaA = Safe(delegate { return a.GetArea(); }) * 1000000.0;
            double areaB = Safe(delegate { return b.GetArea(); }) * 1000000.0;
            double overlap = Math.Min(areaA, areaB);
            double normalDot = normalA != null && normalB != null ? Dot(normalA, normalB) : 0;
            target.Add(new ContactFaceData
            {
                bodyA = bodyA.name,
                bodyB = bodyB.name,
                faceIndexA = FindFaceIndex(bodyA.faces, a),
                faceIndexB = FindFaceIndex(bodyB.faces, b),
                surfaceTypeA = SurfaceType(a),
                surfaceTypeB = SurfaceType(b),
                areaAmm2 = areaA,
                areaBmm2 = areaB,
                normalA = normalA,
                normalB = normalB,
                normalDot = normalDot,
                estimatedOverlapAreaMm2 = overlap,
                coverageOfFaceA = areaA > 0 ? overlap / areaA : 0,
                coverageOfFaceB = areaB > 0 ? overlap / areaB : 0,
                orientation = normalA == null || normalB == null ? "UNKNOWN" :
                    (normalDot < 0 ? "OPPOSING" : "SAME_DIRECTION"),
                overlapMethod = "MODELER_COINCIDENT_FACE_MIN_AREA",
                evidence = "modeler-coincident-face"
            });
        }
    }

    private static void AddSeamCandidates(BodyGeom bodyA, BodyGeom bodyB, PairRelation relation)
    {
        IBody2 targetCopy = bodyA.body.Copy() as IBody2;
        IBody2 toolCopy = bodyB.body.Copy() as IBody2;
        if (targetCopy == null || toolCopy == null) return;
        object[] edges;
        try { edges = ToRawObjectArray(targetCopy.GetIntersectionEdges2(toolCopy, false)); }
        catch (Exception ex) { relation.diagnostics.Add("intersection edges: " + ex.Message); return; }
        for (int i = 0; i < edges.Length; i += 2)
        {
            IEdge edge = edges[i] as IEdge;
            if (edge == null) continue;
            ICurve curve = edge.GetCurve() as ICurve;
            ICurveParamData param = Safe(delegate { return edge.GetCurveParams3(); });
            if (curve == null || param == null) continue;
            double length = Safe(delegate { return curve.GetLength3(param.UMinValue, param.UMaxValue); });
            relation.seamCandidates.Add(new SeamData
            {
                bodyA = bodyA.name,
                bodyB = bodyB.name,
                edgeIndex = i / 2,
                curveType = EnumName(typeof(swCurveTypes_e), param.CurveType),
                lengthMm = length * 1000.0,
                startAssemblyMm = ScalePoint(param.StartPoint, 1000.0),
                endAssemblyMm = ScalePoint(param.EndPoint, 1000.0)
            });
        }
    }

    private static AxisRelation GetAxisRelation(Bounds a, Bounds b, double tolerance)
    {
        AxisRelation r = new AxisRelation();
        Axis(a.minX, a.maxX, b.minX, b.maxX, tolerance, "A_LEFT_OF_B", "A_RIGHT_OF_B", out r.x, out r.gapXmm, out r.overlapXmm);
        Axis(a.minY, a.maxY, b.minY, b.maxY, tolerance, "A_BELOW_B", "A_ABOVE_B", out r.y, out r.gapYmm, out r.overlapYmm);
        Axis(a.minZ, a.maxZ, b.minZ, b.maxZ, tolerance, "A_BEHIND_B", "A_IN_FRONT_OF_B", out r.z, out r.gapZmm, out r.overlapZmm);
        return r;
    }

    private static void Axis(double amin, double amax, double bmin, double bmax, double tolerance,
        string less, string greater, out string relation, out double gap, out double overlap)
    {
        if (amax < bmin - tolerance)
        {
            relation = less;
            gap = bmin - amax;
            overlap = 0;
        }
        else if (bmax < amin - tolerance)
        {
            relation = greater;
            gap = amin - bmax;
            overlap = 0;
        }
        else
        {
            relation = "OVERLAP_OR_TOUCH";
            gap = Math.Max(0, Math.Max(bmin - amax, amin - bmax));
            overlap = Math.Max(0, Math.Min(amax, bmax) - Math.Max(amin, bmin));
        }
    }

    private static double BoxDistance(Bounds a, Bounds b)
    {
        double dx = Math.Max(0, Math.Max(b.minX - a.maxX, a.minX - b.maxX));
        double dy = Math.Max(0, Math.Max(b.minY - a.maxY, a.minY - b.maxY));
        double dz = Math.Max(0, Math.Max(b.minZ - a.maxZ, a.minZ - b.maxZ));
        return Math.Sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static Bounds Union(Bounds a, Bounds b)
    {
        if (a == null) return CloneBounds(b);
        if (b == null) return CloneBounds(a);
        Bounds r = new Bounds
        {
            minX = Math.Min(a.minX, b.minX), minY = Math.Min(a.minY, b.minY), minZ = Math.Min(a.minZ, b.minZ),
            maxX = Math.Max(a.maxX, b.maxX), maxY = Math.Max(a.maxY, b.maxY), maxZ = Math.Max(a.maxZ, b.maxZ)
        };
        CompleteBounds(r);
        return r;
    }

    private static Bounds CloneBounds(Bounds b)
    {
        if (b == null) return null;
        Bounds r = new Bounds { minX = b.minX, minY = b.minY, minZ = b.minZ, maxX = b.maxX, maxY = b.maxY, maxZ = b.maxZ };
        CompleteBounds(r);
        return r;
    }

    private static void CompleteBounds(Bounds b)
    {
        if (b == null) return;
        b.center = new double[] { (b.minX + b.maxX) / 2, (b.minY + b.maxY) / 2, (b.minZ + b.maxZ) / 2 };
        b.size = new double[] { b.maxX - b.minX, b.maxY - b.minY, b.maxZ - b.minZ };
    }

    private static Bounds ToMillimeterBounds(Bounds meters)
    {
        if (meters == null) return null;
        Bounds b = new Bounds
        {
            minX = meters.minX * 1000, minY = meters.minY * 1000, minZ = meters.minZ * 1000,
            maxX = meters.maxX * 1000, maxY = meters.maxY * 1000, maxZ = meters.maxZ * 1000
        };
        CompleteBounds(b);
        return b;
    }

    private static Bounds BoundsFromBox(object raw)
    {
        double[] values = ToDoubleArray(raw);
        if (values.Length < 6) return null;
        Bounds meters = new Bounds
        {
            minX = Math.Min(values[0], values[3]),
            minY = Math.Min(values[1], values[4]),
            minZ = Math.Min(values[2], values[5]),
            maxX = Math.Max(values[0], values[3]),
            maxY = Math.Max(values[1], values[4]),
            maxZ = Math.Max(values[2], values[5])
        };
        CompleteBounds(meters);
        return ToMillimeterBounds(meters);
    }

    private static Bounds FromMillimeterBounds(Bounds mm)
    {
        if (mm == null) return null;
        Bounds b = new Bounds
        {
            minX = mm.minX / 1000, minY = mm.minY / 1000, minZ = mm.minZ / 1000,
            maxX = mm.maxX / 1000, maxY = mm.maxY / 1000, maxZ = mm.maxZ / 1000
        };
        CompleteBounds(b);
        return b;
    }

    private static int FindFaceIndex(List<FaceRef> faces, IFace2 target)
    {
        long targetId = ComIdentity(target);
        foreach (FaceRef f in faces)
            if (ComIdentity(f.face) == targetId) return f.index;
        return -1;
    }

    private static long ComIdentity(object value)
    {
        if (value == null || !Marshal.IsComObject(value)) return 0;
        IntPtr ptr = IntPtr.Zero;
        try { ptr = Marshal.GetIUnknownForObject(value); return ptr.ToInt64(); }
        finally { if (ptr != IntPtr.Zero) Marshal.Release(ptr); }
    }

    private static string SurfaceType(IFace2 face)
    {
        ISurface surface = Safe(delegate { return face.GetSurface() as ISurface; });
        if (surface == null) return "Unknown";
        if (Safe(delegate { return surface.IsPlane(); })) return "Plane";
        if (Safe(delegate { return surface.IsCylinder(); })) return "Cylinder";
        if (Safe(delegate { return surface.IsCone(); })) return "Cone";
        if (Safe(delegate { return surface.IsSphere(); })) return "Sphere";
        if (Safe(delegate { return surface.IsTorus(); })) return "Torus";
        return "SurfaceIdentity(" + Safe(delegate { return surface.Identity(); }) + ")";
    }

    private static double[] FaceNormal(IFace2 face)
    {
        try
        {
            ISurface surface = face.GetSurface() as ISurface;
            if (surface == null || !surface.IsPlane()) return null;
            double[] normal = ToDoubleArray(face.Normal);
            if (normal.Length < 3) return null;
            double length = Math.Sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
            if (length == 0) return null;
            return new double[] { normal[0] / length, normal[1] / length, normal[2] / length };
        }
        catch { return null; }
    }

    private static double Dot(double[] a, double[] b)
    {
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    }

    private static double[] TransformArray(IMathTransform transform)
    {
        return transform == null ? new double[0] : ToDoubleArray(SafeObject(delegate { return transform.ArrayData; }));
    }

    private static double[] Delta(double[] a, double[] b)
    {
        if (a == null || b == null || a.Length < 3 || b.Length < 3) return null;
        return new double[] { b[0] - a[0], b[1] - a[1], b[2] - a[2] };
    }

    private static double[] ScalePoint(object raw, double scale)
    {
        double[] values = ToDoubleArray(raw);
        if (values.Length < 3) return null;
        return new double[] { values[0] * scale, values[1] * scale, values[2] * scale };
    }

    private static double[] ScaleArray(object raw, double scale)
    {
        double[] values = ToDoubleArray(raw);
        for (int i = 0; i < values.Length; i++) values[i] *= scale;
        return values;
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

    private static object[] ToRawObjectArray(object value)
    {
        if (value == null) return new object[0];
        Array array = value as Array;
        if (array == null) return new object[] { value };
        object[] result = new object[array.Length];
        int i = 0;
        foreach (object item in array) result[i++] = item;
        return result;
    }

    private static object SafeObject(Func<object> getter)
    {
        try { return getter(); }
        catch { return null; }
    }

    private static T Safe<T>(Func<T> getter)
    {
        try { return getter(); }
        catch { return default(T); }
    }

    private static string EnumName(Type type, int value)
    {
        string name = Enum.GetName(type, value);
        return name ?? "Unknown(" + value + ")";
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

    private static string FileSha256(string path)
    {
        using (SHA256 sha256 = SHA256.Create())
        using (FileStream stream = File.OpenRead(path))
            return BitConverter.ToString(sha256.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static ProcessAnalysis ReadProcessAnalysis(string path, List<string> diagnostics)
    {
        if (String.IsNullOrEmpty(path)) return null;
        try
        {
            JavaScriptSerializer serializer = new JavaScriptSerializer();
            serializer.MaxJsonLength = Int32.MaxValue;
            RuleFile rules = serializer.Deserialize<RuleFile>(File.ReadAllText(path, Encoding.UTF8));
            if (rules == null || rules.processAnalysis == null)
                throw new InvalidOperationException("processAnalysis is missing.");
            if (rules.processAnalysis.candidateGroups == null)
                rules.processAnalysis.candidateGroups = new List<ProcessCandidateRule>();
            diagnostics.Add("Loaded process candidate rules: " + rules.processAnalysis.candidateGroups.Count + ".");
            return rules.processAnalysis;
        }
        catch (Exception ex)
        {
            throw new InvalidOperationException("Could not read process-analysis rule file " + path + ": " + ex.Message, ex);
        }
    }

    private static double ParsePositive(string text, double fallback)
    {
        double value;
        return Double.TryParse(text, System.Globalization.NumberStyles.Float,
            System.Globalization.CultureInfo.InvariantCulture, out value) && value > 0 ? value : fallback;
    }

    private static void WriteJson(string path, Result result)
    {
        JavaScriptSerializer serializer = new JavaScriptSerializer();
        serializer.MaxJsonLength = Int32.MaxValue;
        serializer.RecursionLimit = 512;
        File.WriteAllText(path, serializer.Serialize(result), new UTF8Encoding(false));
    }
}
