using Autodesk.Revit.DB;
using Autodesk.Revit.DB.ExtensibleStorage;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace DesignDataManager.Revit
{
    /// <summary>A parameter as the database says a family should have it.</summary>
    internal sealed class DdmFamilyParameter
    {
        public DdmFamilyParameter(string name, string guid, string group, bool instance, string value, string formula)
        {
            Name = name;
            Guid = guid;
            Group = group;
            Instance = instance;
            Value = value;
            Formula = formula;
        }

        public string Name { get; }
        public string Guid { get; }
        // A GroupTypeId property name, e.g. "MechanicalAirflow"; "" leaves the group as it is (Other when added).
        public string Group { get; }
        public bool Instance { get; }
        public string Value { get; }
        public string Formula { get; }
    }

    /// <summary>A family's parameters in the database, and its entry as text, to compare with the last applied.</summary>
    internal sealed class DdmFamilySpec
    {
        public DdmFamilySpec(string name, List<DdmFamilyParameter> parameters, string signature)
        {
            Name = name;
            Parameters = parameters;
            Signature = signature;
        }

        public string Name { get; }
        public List<DdmFamilyParameter> Parameters { get; }
        public string Signature { get; }
    }

    /// <summary>The schedules file's "family_parameters" (Python: family_parameter_data).</summary>
    internal sealed class DdmFamilyData
    {
        private DdmFamilyData(string sharedParameterFile, Dictionary<string, DdmFamilySpec> families)
        {
            SharedParameterFile = sharedParameterFile;
            Families = families;
        }

        public string SharedParameterFile { get; }
        public Dictionary<string, DdmFamilySpec> Families { get; }

        /// <summary>The families in a schedules file, or null when it has none (an older app wrote it).</summary>
        public static DdmFamilyData? Load(string path)
        {
            using JsonDocument document = JsonDocument.Parse(File.ReadAllText(path));
            if (!document.RootElement.TryGetProperty("family_parameters", out JsonElement root)
                || root.ValueKind != JsonValueKind.Object)
            {
                return null;
            }
            var families = new Dictionary<string, DdmFamilySpec>();
            foreach (JsonElement family in root.GetProperty("families").EnumerateArray())
            {
                var parameters = new List<DdmFamilyParameter>();
                foreach (JsonElement parameter in family.GetProperty("parameters").EnumerateArray())
                {
                    parameters.Add(new DdmFamilyParameter(
                        Text(parameter, "name"), Text(parameter, "guid"), Text(parameter, "group"),
                        parameter.TryGetProperty("instance", out JsonElement instance) && instance.ValueKind == JsonValueKind.True,
                        Text(parameter, "value"), Text(parameter, "formula")));
                }
                string name = Text(family, "name");
                families[name] = new DdmFamilySpec(name, parameters, family.GetRawText());
            }
            return new DdmFamilyData(Text(root, "shared_parameter_file"), families);
        }

        private static string Text(JsonElement element, string name) =>
            element.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.String
                ? value.GetString() ?? "" : "";
    }

    /// <summary>
    /// Brings the project's families in line with the database's parameters (user, 2026-12-14). A family that
    /// differs is not edited in place: it's renamed "Name - OLD yyyy-MM-dd", keeping its placed instances, and
    /// a clean copy with exactly the database's parameters, formulas, groups, Instance or Type and default
    /// values is loaded under the database's name. Moving instances to the new family is manual for now.
    /// Parameters whose GUID changed (a rename or data type change) are reported, not swapped.
    /// </summary>
    internal static class FamilySync
    {
        // What was last applied to a family: its database entry, on the family element.
        private const string SpecField = "Spec";
        private static readonly Guid SchemaId = new Guid("6f2b9c41-3d7e-4a58-9e16-0c4d8b2a7f93");

        /// <summary>
        /// The project's families the database has, whose entry changed since it was last applied here (or was
        /// never applied). Apply then compares each with the database and leaves those that already match.
        /// </summary>
        public static List<(Family Family, DdmFamilySpec Spec)> Candidates(Document doc, DdmFamilyData data)
        {
            var found = new List<(Family, DdmFamilySpec)>();
            foreach (Family family in new FilteredElementCollector(doc).OfClass(typeof(Family)).Cast<Family>())
            {
                if (family.IsInPlace || !family.IsEditable
                    || !data.Families.TryGetValue(family.Name, out DdmFamilySpec? spec))
                {
                    continue;
                }
                if (Applied(family) != spec.Signature)
                {
                    found.Add((family, spec));
                }
            }
            return found.OrderBy(pair => pair.Item1.Name).ToList();
        }

        /// <summary>Replace each family that differs; returns the summary to show.</summary>
        public static string Apply(Document doc, List<(Family Family, DdmFamilySpec Spec)> families, DdmFamilyData data)
        {
            var replaced = new List<string>();
            var matched = new List<string>();
            var problems = new List<string>();
            string folder = Path.Combine(Path.GetTempPath(), "DDM family sync", System.Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(folder);
            Dictionary<string, ExternalDefinition>? definitions = null;
            foreach ((Family family, DdmFamilySpec spec) in families)
            {
                if (spec.Name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                {
                    problems.Add($"{spec.Name}: its name can't be a file name; left as it is.");
                    continue;
                }
                string path = Path.Combine(folder, spec.Name + ".rfa");
                List<string> differences;
                Document familyDoc = doc.EditFamily(family);
                try
                {
                    differences = Differences(familyDoc.FamilyManager, spec);
                    if (differences.Count > 0)
                    {
                        definitions ??= SharedDefinitions(familyDoc.Application, data.SharedParameterFile);
                        using (var transaction = new Transaction(familyDoc, "Design Data Manager parameters"))
                        {
                            transaction.Start();
                            Update(familyDoc.FamilyManager, spec, definitions, problems);
                            transaction.Commit();
                        }
                        familyDoc.SaveAs(path, new SaveAsOptions { OverwriteExistingFile = true });
                    }
                }
                catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is InvalidOperationException)
                {
                    problems.Add($"{spec.Name}: {ex.Message} Left as it is.");
                    continue;
                }
                finally
                {
                    familyDoc.Close(false);
                }

                using var replace = new Transaction(doc, "Design Data Manager: replace family " + spec.Name);
                try
                {
                    replace.Start();
                    if (differences.Count == 0)
                    {
                        Record(family, spec.Signature);
                        replace.Commit();
                        matched.Add(spec.Name);
                        continue;
                    }
                    string oldName = OldName(doc, spec.Name);
                    family.Name = oldName;
                    if (!doc.LoadFamily(path, out Family loaded) || loaded == null)
                    {
                        replace.RollBack();
                        problems.Add($"{spec.Name}: the updated family couldn't be loaded; left as it is.");
                        continue;
                    }
                    Record(loaded, spec.Signature);
                    replace.Commit();
                    replaced.Add($"{spec.Name} (old version: {oldName}): " + string.Join("; ", differences.Take(4))
                        + (differences.Count > 4 ? $"; and {differences.Count - 4} more" : ""));
                }
                catch (Autodesk.Revit.Exceptions.ApplicationException ex)
                {
                    if (replace.GetStatus() == TransactionStatus.Started)
                    {
                        replace.RollBack();
                    }
                    problems.Add($"{spec.Name}: {ex.Message} Left as it is.");
                }
            }

            var message = new List<string>();
            if (replaced.Count > 0)
            {
                message.Add($"Replaced {replaced.Count} famil{(replaced.Count == 1 ? "y" : "ies")} with a clean copy. "
                    + "Placed instances are still on the old versions; move them to the new families by hand.\n"
                    + string.Join("\n", replaced.Select(line => "  " + line)));
            }
            if (matched.Count > 0)
            {
                message.Add($"Already matched the database: {matched.Count} famil{(matched.Count == 1 ? "y" : "ies")}.");
            }
            if (problems.Count > 0)
            {
                message.Add("Family problems:\n" + string.Join("\n", problems.Select(line => "  " + line)));
            }
            return string.Join("\n\n", message);
        }

        /// <summary>How the family differs from the database, in words; empty when it matches.</summary>
        private static List<string> Differences(FamilyManager manager, DdmFamilySpec spec)
        {
            var differences = new List<string>();
            IList<FamilyParameter> existing = manager.GetParameters();
            foreach (DdmFamilyParameter wanted in spec.Parameters)
            {
                FamilyParameter? parameter = Find(existing, wanted);
                if (parameter == null)
                {
                    differences.Add($"adds {wanted.Name}");
                    continue;
                }
                if (parameter.IsInstance != wanted.Instance)
                {
                    differences.Add($"{wanted.Name} becomes {(wanted.Instance ? "Instance" : "Type")}");
                }
                ForgeTypeId? group = GroupId(wanted.Group);
                if (group != null && parameter.Definition.GetGroupTypeId().TypeId != group.TypeId)
                {
                    differences.Add($"{wanted.Name} moves to {wanted.Group}");
                }
                if ((parameter.Formula ?? "").Trim() != wanted.Formula)
                {
                    differences.Add(wanted.Formula.Length == 0 ? $"{wanted.Name} loses its formula" : $"{wanted.Name} formula");
                }
                else if (wanted.Formula.Length == 0 && wanted.Value.Length > 0 && !ValueMatches(manager, parameter, wanted.Value))
                {
                    differences.Add($"{wanted.Name} = {wanted.Value}");
                }
            }
            foreach (FamilyParameter parameter in existing)
            {
                if (IsRemovable(parameter) && !spec.Parameters.Any(wanted => Matches(parameter, wanted)))
                {
                    differences.Add($"removes {parameter.Definition.Name}");
                }
            }
            return differences;
        }

        /// <summary>Make the family's parameters the database's; needs an open transaction in the family.</summary>
        private static void Update(
            FamilyManager manager, DdmFamilySpec spec, Dictionary<string, ExternalDefinition> definitions, List<string> problems,
            ISet<string>? removeOnly = null)
        {
            var parameters = new Dictionary<DdmFamilyParameter, FamilyParameter>();
            // Every parameter first, so formulas can use the ones just added.
            foreach (DdmFamilyParameter wanted in spec.Parameters)
            {
                FamilyParameter? parameter = Find(manager.GetParameters(), wanted);
                ForgeTypeId? group = GroupId(wanted.Group);
                try
                {
                    if (parameter == null)
                    {
                        if (!definitions.TryGetValue(wanted.Guid.ToLowerInvariant(), out ExternalDefinition? definition))
                        {
                            problems.Add($"{spec.Name}: {wanted.Name} isn't in the shared parameter file; not added.");
                            continue;
                        }
                        parameter = manager.AddParameter(definition, group ?? new ForgeTypeId(string.Empty), wanted.Instance);
                    }
                    else
                    {
                        if (parameter.IsInstance != wanted.Instance)
                        {
                            if (wanted.Instance)
                            {
                                manager.MakeInstance(parameter);
                            }
                            else
                            {
                                manager.MakeType(parameter);
                            }
                        }
                        if (group != null && parameter.Definition is InternalDefinition internalDefinition
                            && internalDefinition.GetGroupTypeId().TypeId != group.TypeId)
                        {
                            internalDefinition.SetGroupTypeId(group);
                        }
                    }
                    parameters[wanted] = parameter;
                }
                catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is ArgumentException)
                {
                    problems.Add($"{spec.Name}: {wanted.Name}: {ex.Message}");
                }
            }
            foreach (KeyValuePair<DdmFamilyParameter, FamilyParameter> pair in parameters)
            {
                try
                {
                    if ((pair.Value.Formula ?? "").Trim() != pair.Key.Formula)
                    {
                        manager.SetFormula(pair.Value, pair.Key.Formula.Length == 0 ? null : pair.Key.Formula);
                    }
                }
                catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is ArgumentException)
                {
                    problems.Add($"{spec.Name}: {pair.Key.Name} formula: {ex.Message}");
                }
            }
            foreach (KeyValuePair<DdmFamilyParameter, FamilyParameter> pair in parameters)
            {
                if (pair.Key.Formula.Length > 0 || pair.Key.Value.Length == 0)
                {
                    continue;
                }
                foreach (FamilyType type in manager.Types)
                {
                    try
                    {
                        manager.CurrentType = type;
                        SetValue(manager, pair.Value, pair.Key.Value);
                    }
                    catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is ArgumentException
                        || ex is FormatException)
                    {
                        problems.Add($"{spec.Name}: {pair.Key.Name} = {pair.Key.Value}: {ex.Message}");
                        break;
                    }
                }
            }
            // Parameters the database doesn't list go last: a formula above may have used one. One a
            // dimension, label or other formula still uses stays, and is reported.
            // Updating in place (the Families tab) removes only the ones chosen there (removeOnly).
            List<FamilyParameter> extra = manager.GetParameters()
                .Where(parameter => IsRemovable(parameter) && !spec.Parameters.Any(wanted => Matches(parameter, wanted))
                    && (removeOnly == null || removeOnly.Contains(parameter.Definition.Name)))
                .ToList();
            for (int pass = 0; pass < 3 && extra.Count > 0; pass++)
            {
                foreach (FamilyParameter parameter in extra.ToList())
                {
                    try
                    {
                        manager.RemoveParameter(parameter);
                        extra.Remove(parameter);
                    }
                    catch (Autodesk.Revit.Exceptions.ApplicationException)
                    {
                        // Another extra may use it; try again after the rest.
                    }
                }
            }
            foreach (FamilyParameter parameter in extra)
            {
                problems.Add($"{spec.Name}: kept {parameter.Definition.Name}, which the database doesn't list: "
                    + "the family still uses it (a dimension, label or formula).");
            }
        }

        private static void SetValue(FamilyManager manager, FamilyParameter parameter, string value)
        {
            switch (parameter.StorageType)
            {
                case StorageType.String:
                    manager.Set(parameter, value);
                    break;
                case StorageType.Integer:
                    if (parameter.Definition.GetDataType() == SpecTypeId.Boolean.YesNo)
                    {
                        string text = value.Trim().ToLowerInvariant();
                        manager.Set(parameter, text == "yes" || text == "y" || text == "true" || text == "1" ? 1 : 0);
                    }
                    else
                    {
                        manager.Set(parameter, int.Parse(value.Trim(), System.Globalization.CultureInfo.InvariantCulture));
                    }
                    break;
                case StorageType.Double:
                    // In the family's own units, as typed in the Family Types dialog.
                    manager.SetValueString(parameter, value);
                    break;
                default:
                    break;  // element references aren't set from text
            }
        }

        private static bool ValueMatches(FamilyManager manager, FamilyParameter parameter, string value)
        {
            FamilyType? type = manager.CurrentType;
            if (type == null || !type.HasValue(parameter))
            {
                return false;
            }
            string current = parameter.StorageType == StorageType.String
                ? type.AsString(parameter) ?? ""
                : type.AsValueString(parameter) ?? "";
            if (parameter.StorageType == StorageType.Integer && parameter.Definition.GetDataType() == SpecTypeId.Boolean.YesNo)
            {
                string wanted = value.Trim().ToLowerInvariant();
                bool yes = wanted == "yes" || wanted == "y" || wanted == "true" || wanted == "1";
                return (type.AsInteger(parameter) == 1) == yes;
            }
            return SameValue(value, current);
        }

        private static readonly System.Text.RegularExpressions.Regex NumberPattern = new System.Text.RegularExpressions.Regex(
            @"^\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*(.*?)\s*$");

        /// <summary>
        /// Whether the database's value and the value as Revit shows it are the same (user, 2026-12-28: the
        /// database's 1 is Revit's 1.000000; Python: family_sync.values_match). Text matches ignoring case;
        /// numbers match by value, a unit on one side only is ignored, and the database's number is rounded to
        /// the decimals Revit shows.
        /// </summary>
        internal static bool SameValue(string wanted, string current)
        {
            string a = (wanted ?? "").Trim(), b = (current ?? "").Trim();
            if (string.Equals(a, b, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
            System.Text.RegularExpressions.Match left = NumberPattern.Match(a), right = NumberPattern.Match(b);
            if (!left.Success || !right.Success
                || !double.TryParse(left.Groups[1].Value, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out double x)
                || !double.TryParse(right.Groups[1].Value, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out double y))
            {
                return false;
            }
            string leftUnit = left.Groups[2].Value, rightUnit = right.Groups[2].Value;
            if (leftUnit.Length > 0 && rightUnit.Length > 0 && !string.Equals(leftUnit, rightUnit, StringComparison.OrdinalIgnoreCase))
            {
                return false;
            }
            string digits = right.Groups[1].Value;
            int decimals = digits.Contains('.') && digits.IndexOfAny(new[] { 'e', 'E' }) < 0
                ? digits.Length - digits.IndexOf('.') - 1 : 0;
            return Math.Abs(Math.Round(x, Math.Min(decimals, 15)) - y) <= 1e-9 * Math.Max(1.0, Math.Max(Math.Abs(x), Math.Abs(y)));
        }

        private static FamilyParameter? Find(IEnumerable<FamilyParameter> parameters, DdmFamilyParameter wanted) =>
            parameters.FirstOrDefault(parameter => Matches(parameter, wanted));

        /// <summary>The same parameter: by GUID when shared, else by name.</summary>
        private static bool Matches(FamilyParameter parameter, DdmFamilyParameter wanted)
        {
            if (parameter.IsShared)
            {
                return string.Equals(parameter.GUID.ToString(), wanted.Guid, StringComparison.OrdinalIgnoreCase);
            }
            return parameter.Definition.Name == wanted.Name;
        }

        /// <summary>A parameter someone added (shared or family), not one of Revit's own.</summary>
        private static bool IsRemovable(FamilyParameter parameter) =>
            parameter.Id.Value > 0
            && !(parameter.Definition is InternalDefinition definition && definition.BuiltInParameter != BuiltInParameter.INVALID);

        /// <summary>
        /// A family's parameters as the Families tab compares them (user, 2026-12-23; Python: family_sync): the
        /// ones someone added, each with its GUID when shared, Instance or Type, group, formula and the current
        /// type's value as Revit shows it. Opens the family in the background and closes it unchanged.
        /// </summary>
        public static JsonObject Read(Document doc, Family family)
        {
            var parameters = new JsonArray();
            Document familyDoc = doc.EditFamily(family);
            try
            {
                FamilyManager manager = familyDoc.FamilyManager;
                FamilyType? type = manager.CurrentType;
                foreach (FamilyParameter parameter in manager.GetParameters().OrderBy(item => item.Definition.Name))
                {
                    if (!IsRemovable(parameter))
                    {
                        continue;
                    }
                    string value = "";
                    if (type != null && type.HasValue(parameter))
                    {
                        value = parameter.StorageType == StorageType.String
                            ? type.AsString(parameter) ?? ""
                            : type.AsValueString(parameter) ?? "";
                    }
                    parameters.Add(new JsonObject
                    {
                        ["name"] = parameter.Definition.Name,
                        ["guid"] = parameter.IsShared ? parameter.GUID.ToString() : "",
                        ["shared"] = parameter.IsShared,
                        ["instance"] = parameter.IsInstance,
                        ["group"] = GroupName(parameter.Definition.GetGroupTypeId()),
                        ["formula"] = (parameter.Formula ?? "").Trim(),
                        ["value"] = value,
                    });
                }
            }
            finally
            {
                familyDoc.Close(false);
            }
            return new JsonObject
            {
                ["found"] = true,
                ["category"] = family.FamilyCategory?.Name ?? "",
                ["read_at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm"),
                ["read_by"] = Environment.UserName,
                ["parameters"] = parameters,
            };
        }

        /// <summary>
        /// Bring one family in line with the database in place (user, 2026-12-23: the Families tab), keeping its
        /// placed instances: the family is edited and loaded back over itself. Parameters the database doesn't
        /// list stay, except those in ``remove``. Returns the summary line; problems go to ``problems``.
        /// </summary>
        public static string UpdateInPlace(Document doc, Family family, DdmFamilySpec spec, DdmFamilyData data,
            ISet<string> remove, List<string> problems)
        {
            Document familyDoc = doc.EditFamily(family);
            try
            {
                List<string> differences = Differences(familyDoc.FamilyManager, spec)
                    .Where(line => !line.StartsWith("removes ", StringComparison.Ordinal)
                        || remove.Contains(line.Substring("removes ".Length)))
                    .ToList();
                if (differences.Count == 0)
                {
                    return $"{spec.Name}: already matches the database.";
                }
                Dictionary<string, ExternalDefinition> definitions = SharedDefinitions(familyDoc.Application, data.SharedParameterFile);
                using (var transaction = new Transaction(familyDoc, "Design Data Manager parameters"))
                {
                    transaction.Start();
                    Update(familyDoc.FamilyManager, spec, definitions, problems, remove);
                    transaction.Commit();
                }
                Family loaded = familyDoc.LoadFamily(doc, new OverwriteFamily());
                using (var record = new Transaction(doc, "Design Data Manager: record family " + spec.Name))
                {
                    record.Start();
                    Record(loaded ?? family, spec.Signature);
                    record.Commit();
                }
                return $"{spec.Name}: " + string.Join("; ", differences.Take(6))
                    + (differences.Count > 6 ? $"; and {differences.Count - 6} more" : "");
            }
            finally
            {
                familyDoc.Close(false);
            }
        }

        /// <summary>Loading a family over itself: take the family's parameter values too.</summary>
        private sealed class OverwriteFamily : IFamilyLoadOptions
        {
            public bool OnFamilyFound(bool familyInUse, out bool overwriteParameterValues)
            {
                overwriteParameterValues = true;
                return true;
            }

            public bool OnSharedFamilyFound(Family sharedFamily, bool familyInUse, out FamilySource source,
                out bool overwriteParameterValues)
            {
                source = FamilySource.Family;
                overwriteParameterValues = true;
                return true;
            }
        }

        private static Dictionary<string, string>? _groupNames;

        /// <summary>A GroupTypeId's property name, e.g. "MechanicalAirflow"; "" for Other (no group).</summary>
        private static string GroupName(ForgeTypeId? id)
        {
            if (id == null || string.IsNullOrEmpty(id.TypeId))
            {
                return "";
            }
            if (_groupNames == null)
            {
                _groupNames = new Dictionary<string, string>();
                foreach (PropertyInfo property in typeof(GroupTypeId).GetProperties(BindingFlags.Public | BindingFlags.Static))
                {
                    if (property.GetValue(null) is ForgeTypeId value && !string.IsNullOrEmpty(value.TypeId)
                        && !_groupNames.ContainsKey(value.TypeId))
                    {
                        _groupNames[value.TypeId] = property.Name;
                    }
                }
            }
            return _groupNames.TryGetValue(id.TypeId, out string? name) ? name : "";
        }

        private static ForgeTypeId? GroupId(string name)
        {
            if (name.Length == 0)
            {
                return null;
            }
            PropertyInfo? property = typeof(GroupTypeId).GetProperty(name, BindingFlags.Public | BindingFlags.Static);
            return property?.GetValue(null) as ForgeTypeId;
        }

        /// <summary>The shared parameter file's definitions by GUID (lowercase). Revit's own setting is put back.</summary>
        private static Dictionary<string, ExternalDefinition> SharedDefinitions(
            Autodesk.Revit.ApplicationServices.Application application, string path)
        {
            var definitions = new Dictionary<string, ExternalDefinition>();
            if (path.Length == 0 || !File.Exists(path))
            {
                throw new InvalidOperationException($"The shared parameter file isn't there: {path}. Save in the Design Data Manager first.");
            }
            string previous = application.SharedParametersFilename;
            try
            {
                application.SharedParametersFilename = path;
                DefinitionFile? file = application.OpenSharedParameterFile();
                if (file == null)
                {
                    throw new InvalidOperationException($"Revit couldn't read the shared parameter file: {path}.");
                }
                foreach (DefinitionGroup group in file.Groups)
                {
                    foreach (Definition definition in group.Definitions)
                    {
                        if (definition is ExternalDefinition external)
                        {
                            definitions[external.GUID.ToString().ToLowerInvariant()] = external;
                        }
                    }
                }
            }
            finally
            {
                application.SharedParametersFilename = previous;
            }
            return definitions;
        }

        /// <summary>"Name - OLD yyyy-MM-dd", with " (2)", " (3)"... when the day already has one.</summary>
        private static string OldName(Document doc, string name)
        {
            var taken = new HashSet<string>(new FilteredElementCollector(doc).OfClass(typeof(Family)).Select(family => family.Name));
            string baseName = $"{name} - OLD {DateTime.Now:yyyy-MM-dd}";
            string candidate = baseName;
            for (int number = 2; taken.Contains(candidate); number++)
            {
                candidate = $"{baseName} ({number})";
            }
            return candidate;
        }

        private static string? Applied(Family family)
        {
            Schema? schema = Schema.Lookup(SchemaId);
            if (schema == null)
            {
                return null;
            }
            Entity entity = family.GetEntity(schema);
            return entity.IsValid() ? entity.Get<string>(SpecField) : null;
        }

        /// <summary>Remember the database entry applied to a family; needs an open transaction.</summary>
        private static void Record(Family family, string signature)
        {
            Schema schema = Schema.Lookup(SchemaId) ?? BuildSchema();
            var entity = new Entity(schema);
            entity.Set(SpecField, signature);
            family.SetEntity(entity);
        }

        private static Schema BuildSchema()
        {
            var builder = new SchemaBuilder(SchemaId);
            builder.SetSchemaName("DdmFamilyApplied");
            builder.SetReadAccessLevel(AccessLevel.Public);
            builder.SetWriteAccessLevel(AccessLevel.Public);
            builder.AddSimpleField(SpecField, typeof(string));
            return builder.Finish();
        }
    }
}
