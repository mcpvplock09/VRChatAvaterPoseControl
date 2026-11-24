#if UNITY_EDITOR
using System.Linq;
using UnityEditor;
using UnityEngine;
using PackageInfo = UnityEditor.PackageManager.PackageInfo;

namespace Minito.OSCPose.Bootstrap
{
    internal static class MinitoOSCPoseDependencyBootstrap
    {
        private const string ShownKey = "Minito.OSCPOSE.DependencyWarning.3.1.1";

        [InitializeOnLoadMethod]
        private static void CheckDependencies()
        {
            if (Application.isBatchMode)
            {
                return;
            }
            EditorApplication.delayCall += () =>
            {
                string[] required =
                {
                    "com.vrchat.avatars",
                    "nadena.dev.ndmf",
                    "nadena.dev.modular-avatar",
                };
                string[] installed = PackageInfo.GetAllRegisteredPackages()
                    .Select(package => package.name)
                    .ToArray();
                string[] missing = required
                    .Where(name => !installed.Contains(name))
                    .ToArray();
                if (missing.Length == 0 ||
                    EditorPrefs.GetBool(ShownKey, false))
                {
                    return;
                }
                EditorPrefs.SetBool(ShownKey, true);
                EditorUtility.DisplayDialog(
                    "Minito_OSCPOSE dependencies",
                    "Install these packages through VRChat Creator Companion " +
                    "before installing the Minito prefab:\n\n- " +
                    string.Join("\n- ", missing),
                    "OK"
                );
            };
        }
    }
}
#endif
