#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEngine;
using VRC.SDK3.Avatars.Components;
using PackageInfo = UnityEditor.PackageManager.PackageInfo;

namespace APC
{
    public sealed class AvatarPoseControlInstallerWindow : EditorWindow
    {
        private const string Version = "3.1.1";
        private const string PrefabFileName = "APC.prefab";
        private const string AutoOpenKey = "APC.InstallerShown." + Version;
        private const string NdmfPackageName = "nadena.dev.ndmf";
        private const string ModularAvatarPackageName = "nadena.dev.modular-avatar";
        private const string VrcAvatarPackageName = "com.vrchat.avatars";

        private VRCAvatarDescriptor _avatar;
        private Vector2 _scroll;

        [MenuItem("Tools/APC/Install or Remove Prefab", priority = 10)]
        public static void Open()
        {
            AvatarPoseControlInstallerWindow window =
                GetWindow<AvatarPoseControlInstallerWindow>();
            window.titleContent = new GUIContent("APC");
            window.RefreshAvatar();
            window.Show();
        }

        [InitializeOnLoadMethod]
        private static void AutoOpenAfterImport()
        {
            if (Application.isBatchMode || EditorApplication.isPlayingOrWillChangePlaymode)
            {
                return;
            }
            if (EditorPrefs.GetBool(AutoOpenKey, false))
            {
                return;
            }

            EditorApplication.delayCall += () =>
            {
                if (EditorPrefs.GetBool(AutoOpenKey, false))
                {
                    return;
                }
                EditorPrefs.SetBool(AutoOpenKey, true);
                Open();
            };
        }

        private void OnEnable()
        {
            RefreshAvatar();
        }

        private void OnSelectionChange()
        {
            RefreshAvatar();
            Repaint();
        }

        private void RefreshAvatar()
        {
            GameObject selected = Selection.activeGameObject;
            _avatar = selected != null
                ? selected.GetComponentInParent<VRCAvatarDescriptor>()
                : null;
        }

        private void OnGUI()
        {
            _scroll = EditorGUILayout.BeginScrollView(_scroll);
            EditorGUILayout.LabelField(
                "VRChatAvaterPoseControl · NDMF + Modular Avatar",
                EditorStyles.boldLabel
            );
            EditorGUILayout.HelpBox(
                "Install the optional APC prefab under a VRChat Avatar. " +
                "NDMF creates Modular Avatar parameters, animator merge " +
                "components, and the expression menu during build.",
                MessageType.Info
            );

            DrawDependencyStatus();
            EditorGUILayout.Space(8);

            EditorGUILayout.LabelField("Target Avatar", EditorStyles.boldLabel);
            using (new EditorGUILayout.HorizontalScope())
            {
                EditorGUILayout.ObjectField(
                    _avatar,
                    typeof(VRCAvatarDescriptor),
                    true
                );
                if (GUILayout.Button("Use Selection", GUILayout.Width(110)))
                {
                    RefreshAvatar();
                }
            }

            List<AvatarPoseControlReceiver> receivers = GetReceivers(_avatar);
            if (_avatar == null)
            {
                EditorGUILayout.HelpBox(
                    "Select the Avatar root or any child under it.",
                    MessageType.Warning
                );
            }
            else if (receivers.Count == 0)
            {
                EditorGUILayout.HelpBox(
                    "No APC prefab or installation marker is currently under this Avatar.",
                    MessageType.None
                );
            }
            else if (receivers.Count == 1)
            {
                EditorGUILayout.HelpBox(
                    "One APC installation is present.",
                    MessageType.Info
                );
            }
            else
            {
                EditorGUILayout.HelpBox(
                    "Multiple APC installations were found. Remove them " +
                    "before building or keep exactly one prefab.",
                    MessageType.Error
                );
            }

            DrawGazeStatus(receivers);
            EditorGUILayout.Space(8);
            using (new EditorGUI.DisabledScope(
                       _avatar == null || receivers.Count > 0 || !DependenciesValid()
                   ))
            {
                if (GUILayout.Button("Install Prefab", GUILayout.Height(34)))
                {
                    InstallPrefab();
                }
            }

            using (new EditorGUI.DisabledScope(
                       _avatar == null || receivers.Count == 0
                   ))
            {
                if (GUILayout.Button("Remove / Uninstall Prefab", GUILayout.Height(30)))
                {
                    RemovePrefab();
                }
            }

            if (GUILayout.Button("Do Not Install / Close", GUILayout.Height(28)))
            {
                Close();
            }

            EditorGUILayout.HelpBox(
                "Choosing Do Not Install leaves the Avatar unchanged. " +
                "Remove / Uninstall deletes only APC marker objects and " +
                "lets the next NDMF build remove generated layers and parameters.",
                MessageType.None
            );
            EditorGUILayout.EndScrollView();
        }

        private void DrawGazeStatus(List<AvatarPoseControlReceiver> receivers)
        {
            if (_avatar == null)
            {
                return;
            }
            AvatarPoseControlReceiver receiver = receivers.FirstOrDefault();
            APCGazeDetection gaze = APCGazeCompatibilityBuilder.InspectAvatar(
                _avatar,
                _avatar.gameObject,
                receiver == null || receiver.enableGazeCompatibility
            );
            var lines = new List<string>();
            lines.Add(gaze.EyeBones
                ? "Humanoid eye bones: detected"
                : "Humanoid eye bones: not detected");
            lines.Add(gaze.FaceEmo
                ? "FaceEmo: detected" + (gaze.FaceEmoEyeAnimation
                    ? " (eye-animation states present)"
                    : " (Eye Tracking expressions detected)")
                : "FaceEmo: not detected");
            lines.Add(gaze.FaceTracking
                ? "Face Tracking descriptor: enabled"
                : "Face Tracking descriptor: not detected");
            lines.Add(gaze.HasEyeShapeRoute
                ? $"Lume/Triturbo shapes: {gaze.ShapeUp}, {gaze.ShapeDown}, {gaze.ShapeLeft}, {gaze.ShapeRight}" +
                  (gaze.LumeOptic ? " (Lume Optic)" : "")
                : "Lume/Triturbo shapes: no complete Up/down/Left/Right route");
            lines.Add(gaze.EyeLookForwarding
                ? "Native Eye Look forwarding: detected"
                : "Native Eye Look forwarding: verify Eye Gaze Mode = Both in the SDK");
            lines.Add(
                "Gaze override: " +
                (APCGazeCompatibilityBuilder.ShouldGenerateOverride(
                    receiver == null || receiver.enableGazeCompatibility,
                    receiver != null && receiver.alwaysGenerateGazeOverrideLayer,
                    gaze)
                    ? "will be generated at weight 0"
                    : "not required"));

            EditorGUILayout.LabelField("Eye Gaze Compatibility", EditorStyles.boldLabel);
            EditorGUILayout.HelpBox(
                string.Join("\n", lines),
                gaze.HasEyeRoute ? MessageType.Info : MessageType.Warning
            );
        }

        private void DrawDependencyStatus()
        {
            EditorGUILayout.LabelField("Dependencies", EditorStyles.boldLabel);
            DrawDependency(
                VrcAvatarPackageName,
                "VRChat Avatars SDK",
                3,
                5,
                0
            );
            DrawDependency(NdmfPackageName, "NDMF", 1, 14, 1);
            DrawDependency(
                ModularAvatarPackageName,
                "Modular Avatar",
                1,
                17,
                1
            );
        }

        private static void DrawDependency(
            string packageName,
            string label,
            int major,
            int minor,
            int patch
        )
        {
            PackageInfo package = FindPackage(packageName);
            bool valid = package != null &&
                         VersionAtLeast(package.version, major, minor, patch);
            EditorGUILayout.LabelField(
                label,
                valid
                    ? package.version
                    : "Missing or older than " + major + "." + minor + "." + patch,
                valid ? EditorStyles.label : EditorStyles.boldLabel
            );
        }

        private static bool DependenciesValid()
        {
            return PackageAtLeast(VrcAvatarPackageName, 3, 5, 0) &&
                   PackageAtLeast(NdmfPackageName, 1, 14, 1) &&
                   PackageAtLeast(ModularAvatarPackageName, 1, 17, 1);
        }

        private static bool PackageAtLeast(
            string name,
            int major,
            int minor,
            int patch
        )
        {
            PackageInfo package = FindPackage(name);
            return package != null &&
                   VersionAtLeast(package.version, major, minor, patch);
        }

        private static PackageInfo FindPackage(string name)
        {
            return PackageInfo.GetAllRegisteredPackages()
                .FirstOrDefault(package => package.name == name);
        }

        private static bool VersionAtLeast(
            string version,
            int major,
            int minor,
            int patch
        )
        {
            Match match = Regex.Match(version ?? string.Empty, @"\d+");
            if (!match.Success)
            {
                return false;
            }
            int[] expected = { major, minor, patch };
            int cursor = 0;
            foreach (int wanted in expected)
            {
                if (cursor >= version.Length)
                {
                    return false;
                }
                Match partMatch = Regex.Match(version.Substring(cursor), @"\d+");
                if (!partMatch.Success)
                {
                    return false;
                }
                int actual = int.Parse(partMatch.Value);
                if (actual != wanted)
                {
                    return actual > wanted;
                }
                cursor += partMatch.Index + partMatch.Length;
                while (cursor < version.Length &&
                       !char.IsDigit(version[cursor]))
                {
                    cursor++;
                }
            }
            return true;
        }

        private static List<AvatarPoseControlReceiver> GetReceivers(
            VRCAvatarDescriptor avatar
        )
        {
            return avatar == null
                ? new List<AvatarPoseControlReceiver>()
                : avatar.GetComponentsInChildren<AvatarPoseControlReceiver>(true)
                    .ToList();
        }

        private void InstallPrefab()
        {
            if (!DependenciesValid())
            {
                EditorUtility.DisplayDialog(
                    "APC",
                    "Install VRChat Avatars SDK, NDMF, and Modular Avatar " +
                    "through VRChat Creator Companion first.",
                    "OK"
                );
                return;
            }
            if (_avatar == null)
            {
                return;
            }
            if (GetReceivers(_avatar).Count > 0)
            {
                EditorUtility.DisplayDialog(
                    "APC",
                    "This Avatar already has a APC installation. Remove it " +
                    "before installing another prefab.",
                    "OK"
                );
                return;
            }

            GameObject prefab = LoadPrefab();
            if (prefab == null)
            {
                EditorUtility.DisplayDialog(
                    "APC",
                    "Could not find APC.prefab in this package.",
                    "OK"
                );
                return;
            }

            GameObject instance = PrefabUtility.InstantiatePrefab(
                prefab,
                _avatar.transform
            ) as GameObject;
            if (instance == null)
            {
                return;
            }
            Undo.RegisterCreatedObjectUndo(instance, "Install APC");
            instance.name = "APC";
            instance.transform.localPosition = Vector3.zero;
            instance.transform.localRotation = Quaternion.identity;
            instance.transform.localScale = Vector3.one;
            Selection.activeGameObject = instance;
            EditorGUIUtility.PingObject(instance);
            Repaint();
        }

        private void RemovePrefab()
        {
            List<AvatarPoseControlReceiver> receivers = GetReceivers(_avatar);
            if (_avatar == null || receivers.Count == 0)
            {
                return;
            }
            if (!EditorUtility.DisplayDialog(
                    "Remove APC",
                    "Remove all APC prefab / installation markers under '" +
                    _avatar.gameObject.name + "'?",
                    "Remove",
                    "Cancel"
                ))
            {
                return;
            }

            HashSet<GameObject> roots = new HashSet<GameObject>();
            foreach (AvatarPoseControlReceiver receiver in receivers)
            {
                if (receiver == null)
                {
                    continue;
                }
                GameObject outermost =
                    PrefabUtility.GetOutermostPrefabInstanceRoot(receiver.gameObject);
                GameObject root = outermost != null
                    ? outermost
                    : receiver.gameObject;
                if (root != null && root != _avatar.gameObject)
                {
                    roots.Add(root);
                }
                else
                {
                    Undo.DestroyObjectImmediate(receiver);
                }
            }
            foreach (GameObject root in roots)
            {
                if (root != null)
                {
                    Undo.DestroyObjectImmediate(root);
                }
            }
            Repaint();
        }

        private static GameObject LoadPrefab()
        {
            string[] candidates =
            {
                "Assets/VRChatAvaterPoseControl/Runtime/Prefabs/" + PrefabFileName,
                "Packages/com.mcpvplock09.vrchat-avatar-pose-control/Runtime/Prefabs/" +
                PrefabFileName,
            };
            foreach (string path in candidates)
            {
                GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
                if (prefab != null)
                {
                    return prefab;
                }
            }

            string guid = AssetDatabase.FindAssets(
                    "APC t:Prefab"
                )
                .FirstOrDefault(candidate =>
                    System.IO.Path.GetFileNameWithoutExtension(
                        AssetDatabase.GUIDToAssetPath(candidate)
                    ) == "VRChatAvaterPoseControl"
                );
            return string.IsNullOrEmpty(guid)
                ? null
                : AssetDatabase.LoadAssetAtPath<GameObject>(
                    AssetDatabase.GUIDToAssetPath(guid)
                );
        }
    }
}
#endif
