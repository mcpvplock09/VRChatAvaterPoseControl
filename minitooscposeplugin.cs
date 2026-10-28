// ============================================================================
// Minito_OSCPOSE - Avatar Bone Remapping & TDM OSC Streamer for VRChat SDK3
// ============================================================================
// Dependencies:
//   - VRChat SDK3 Avatars (3.5.0+)
//   - NDMF (nadena.dev.ndmf 1.3.0+)
//   - Modular Avatar (nadena.dev.modular-avatar 1.9.0+)
//
// Core Mecanim Architecture (Why Lying Down & Height Adjustment Work 100%):
//   1. Layer 0 (`Minito_OSC_BaseRootPose`, `AnimatorLayerBlendingMode.Override`):
//      - In Unity Mecanim, procedural `AnimationClip`s on `Additive` layers cannot set
//        absolute `RootT` (height) or `RootQ` (body tilt) because Unity subtracts Frame 0
//        from Frame t (`clip(t) - clip(0) = 0`), and clips without muscle curves are not
//        compiled as Humanoid `MuscleClip`s.
//      - Therefore, `RootT.y` (both `Minito/OSC/Height` Menu Radial Puppet AND
//        `Minito/Muscle/93` Animation Height) and `RootQ` (`Minito/Muscle/90` Pitch X
//        for prone/supine lying down, and `Minito/Muscle/91` Roll Z for side-lying) are
//        driven directly inside **Layer 0 (`Override`)**!
//      - Every clip in Layer 0's `Override` BlendTree is cloned from `neutralZeroClip`
//        (containing all 89 Humanoid Muscle curves at `0.0f` so Unity compiles it as a
//        true Humanoid `MuscleClip`) with `RootT` and `RootQ` baked into pose.
//   2. Layers 1..89 (`AnimatorLayerBlendingMode.Additive`):
//      - Each layer animates ONLY its single Humanoid Muscle float (`-1.0f` to `+1.0f`)
//        and does NOT bind `RootT` or `RootQ`, adding all 89 body & finger joint angles
//        cleanly on top of Layer 0's lying/standing root pose and height!
// ============================================================================

using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;
using VRC.SDK3.Avatars.Components;
using VRC.SDK3.Avatars.ScriptableObjects;
using VRC.SDKBase;

#if UNITY_EDITOR
using UnityEditor;
using UnityEditor.Animations;
using nadena.dev.ndmf;
using nadena.dev.modular_avatar.core;

// NDMF requires [ExportsPlugin] to be declared at the assembly level
[assembly: ExportsPlugin(typeof(Minito.OSCPose.MinitoOSCPoseNDMFPlugin))]
#endif

namespace Minito.OSCPose
{
    /// <summary>
    /// Component attached to a child GameObject of the VRChat Avatar.
    /// Processed non-destructively by <see cref="MinitoOSCPoseNDMFPlugin"/> during NDMF build.
    /// </summary>
    [AddComponentMenu("Minito OSCPOSE/Minito OSC Pose Receiver (MA + NDMF)")]
    [DisallowMultipleComponent]
    public class MinitoOSCPoseReceiver : MonoBehaviour, IEditorOnly
    {
        [Header("1. 參數同步設定 (Parameter Synchronization)")]
        [Tooltip("是否在安裝時啟用 VRChat 網路參數同步 (分時多工傳輸 TDM)。\n" +
                 "• 勾選 (啟用同步): 透過 Index + Value 分時多工同步全身、手指、躺臥旋轉與高度，僅佔用 27 ~ 43 bits 同步空間，其他玩家也能看到動作。\n" +
                 "• 不勾選 (僅本地): 所有參數設為 Local Only (佔用 0 bits 網路空間)，支援 TDM 與直連高速串流。")]
        public bool enableParameterSync = true;

        [Tooltip("分時多工 (TDM) 並行匯流排通道數 (1 ~ 4)。\n" +
                 "• 1 組匯流排 = 27 bits (含高度轉盤同步)\n" +
                 "• 2 組匯流排 = 43 bits (推薦：兼顧極低記憶體佔用與雙倍更新率)\n" +
                 "• 4 組匯流排 = 75 bits")]
        [Range(1, 4)]
        public int tdmBusCount = 2;

        [Header("2. 骨骼、躺臥旋轉與手指範圍設定")]
        [Tooltip("包含雙手 20 根手指骨骼肌肉 (共 40 個手指肌肉通道，索引 55..94)。")]
        public bool includeFingerMuscles = true;

        [Tooltip("選單『高度調整 (Height)』轉盤的最大上下調整幅度 (公尺)。預設 1.5 公尺。")]
        [Range(0.5f, 3.0f)]
        public float maxMenuHeightOffset = 1.5f;

        [Header("3. Avatar Pose System & FaceEmo 整合設定")]
        [Tooltip("自動透過 Modular Avatar Menu Installer 在 Expression Menu 建立『OSC 動作開關』、『暫停串流』、『高度調整轉盤』與『重置高度』。")]
        public bool installExpressionMenu = true;

        [Tooltip("維持啟用狀態於重進世界時 (Saved Parameter)。建議關閉以免進場時意外鎖住動作。")]
        public bool saveEnableParameter = false;

        /// <summary>
        /// Calculates the exact VRChat synced parameter bit usage based on current settings.
        /// </summary>
        public int GetEstimatedSyncedBits()
        {
            if (!enableParameterSync)
            {
                return 0;
            }
            // Enable (1 bit Bool) + Freeze (1 bit Bool) + ResetHeight (1 bit Bool) + Height (8 bit Float)
            // + tdmBusCount * (Index 8-bit Int + Value 8-bit Float)
            return 11 + (tdmBusCount * 16);
        }
    }

#if UNITY_EDITOR
    // ========================================================================
    // HUMANOID MUSCLE & ROOT CHANNEL METADATA (Channels 1..93)
    // ========================================================================
    public static class MinitoMuscleMap
    {
        public const int CHANNEL_ROOT_PITCH = 90;  // RootQ Pitch X (-180°..+180°, Prone/Supine lying down)
        public const int CHANNEL_ROOT_ROLL = 91;   // RootQ Roll Z  (-180°..+180°, Side lying)
        public const int CHANNEL_ROOT_YAW = 92;    // RootQ Yaw Y   (-180°..+180°, Facing direction)
        public const int CHANNEL_ROOT_HEIGHT = 93; // RootT.y       (-1.5m..+1.5m, Animation hip height offset)

        public struct MuscleChannel
        {
            public int ChannelId;       // 1..89 for Humanoid Muscles
            public int UnityMuscleIdx;  // 0..94 in HumanTrait.MuscleName
            public string MuscleName;   // HumanTrait.MuscleName[UnityMuscleIdx]
            public string AnimatorAttr; // Attribute name inside Unity AnimationClip
            public bool IsFinger;
        }

        private static readonly string[] FingerNames = { "Thumb", "Index", "Middle", "Ring", "Little" };
        private static readonly string[] FingerSubProps = { "1 Stretched", "Spread", "2 Stretched", "3 Stretched" };

        public static List<MuscleChannel> GetActiveMuscleChannels(bool includeFingers = true)
        {
            var list = new List<MuscleChannel>(89);
            string[] allNames = HumanTrait.MuscleName;
            int channelCounter = 1;

            for (int uIdx = 0; uIdx < allNames.Length; uIdx++)
            {
                // Skip indices 15..20 (Left/Right Eye & Jaw) so FaceEmo has 100% control over facial expressions!
                if (uIdx >= 15 && uIdx <= 20)
                {
                    continue;
                }

                bool isFinger = uIdx >= 55;
                if (isFinger && !includeFingers)
                {
                    continue;
                }

                string hName = allNames[uIdx];
                string animAttr = GetUnityAnimAttributeName(uIdx, hName);

                list.Add(new MuscleChannel
                {
                    ChannelId = channelCounter,
                    UnityMuscleIdx = uIdx,
                    MuscleName = hName,
                    AnimatorAttr = animAttr,
                    IsFinger = isFinger
                });

                channelCounter++;
            }

            return list;
        }

        public static List<int> GetAllTDMChannelIds(bool includeFingers = true)
        {
            var muscles = GetActiveMuscleChannels(includeFingers);
            var ids = new List<int>(muscles.Count + 4);
            foreach (var m in muscles)
            {
                ids.Add(m.ChannelId);
            }
            ids.Add(CHANNEL_ROOT_PITCH);
            ids.Add(CHANNEL_ROOT_ROLL);
            ids.Add(CHANNEL_ROOT_YAW);
            ids.Add(CHANNEL_ROOT_HEIGHT);
            return ids;
        }

        public static string GetUnityAnimAttributeName(int unityIdx, string humanTraitName)
        {
            if (unityIdx < 55)
            {
                return humanTraitName;
            }

            int offset = unityIdx - 55;
            string side = offset < 20 ? "LeftHand" : "RightHand";
            int handOffset = offset % 20;
            int fingerIdx = handOffset / 4;
            int propIdx = handOffset % 4;

            return $"{side}.{FingerNames[fingerIdx]}.{FingerSubProps[propIdx]}";
        }
    }

    // ========================================================================
    // CUSTOM INSPECTOR, INSTALLER & BOOTH POSE SET EXPORTER
    // ========================================================================
    [CustomEditor(typeof(MinitoOSCPoseReceiver))]
    public class MinitoOSCPoseReceiverEditor : Editor
    {
        public override void OnInspectorGUI()
        {
            serializedObject.Update();
            var receiver = (MinitoOSCPoseReceiver)target;

            EditorGUILayout.Space(4);
            EditorGUILayout.LabelField("Minito_OSCPOSE (NDMF + Modular Avatar)", EditorStyles.boldLabel);

            EditorGUILayout.HelpBox(
                "• 建置時將由 NDMF 自動生成 Modular Avatar Parameters、Merge Animator (FX + Action) 與 Menu Item。\n" +
                "• 第 0 層 (Override) 直接驅動完整 Humanoid RootQ (趴下/仰臥/側躺) 與 RootT.y (選單高度轉盤 + 動作高度)，第 1..89 層 (Additive) 獨立疊加全身與手指肌肉。\n" +
                "• 已自動排除眼球與下顎骨骼 (Indices 15..20) 及所有 BlendShapes，完美相容 FaceEmo。",
                MessageType.Info);

            DrawDefaultInspector();

            EditorGUILayout.Space(6);
            int bits = receiver.GetEstimatedSyncedBits();
            int channelCount = (receiver.includeFingerMuscles ? 89 : 49) + 4;

            string syncSummary = receiver.enableParameterSync
                ? $"【已啟用參數同步 (分時多工 TDM)】\n• 同步匯流排數: {receiver.tdmBusCount} 組\n• 網路同步記憶體佔用: {bits} bits / 256 bits (含高度轉盤同步)\n• 支援總通道數: {channelCount} 個 (含軀幹、四肢、躺臥旋轉、高度與雙手 40 指節)"
                : $"【未啟用參數同步 (僅本地端顯示)】\n• 網路同步記憶體佔用: 0 bits / 256 bits (全部參數設為 Local Only)\n• 支援總通道數: {channelCount} 個";

            EditorGUILayout.HelpBox(syncSummary, receiver.enableParameterSync ? MessageType.None : MessageType.Warning);

            serializedObject.ApplyModifiedProperties();
        }

        [MenuItem("Tools/Minito_OSCPOSE/安裝 Minito_OSCPOSE 至選取的 Avatar...", priority = 10)]
        public static void InstallToSelectedAvatar()
        {
            GameObject selected = Selection.activeGameObject;
            VRCAvatarDescriptor avatar = selected != null ? selected.GetComponentInParent<VRCAvatarDescriptor>() : null;

            if (avatar == null)
            {
                EditorUtility.DisplayDialog(
                    "Minito_OSCPOSE 安裝提示",
                    "請先在 Hierarchy 選取你的 VRChat Avatar (需包含 VRCAvatarDescriptor)！",
                    "確定");
                return;
            }

            int choice = EditorUtility.DisplayDialogComplex(
                "Minito_OSCPOSE 安裝設定 - 參數同步選擇",
                "請選擇是否啟用 VRChat 參數網路同步 (Parameter Sync)：\n\n" +
                "• 【啟用同步 (TDM 分時多工)】：使用 Index + Value 分時多工傳輸，包含全身、手指、躺臥方向與選單高度轉盤共 93 個通道，僅佔用 43 bits (2 組匯流排)，房間內其他玩家皆可看到動作與高度調整。\n\n" +
                "• 【不啟用同步 (僅本地端)】：所有參數設為 Local Only，佔用 0 bits 同步空間，僅自己視角可見。",
                "啟用參數同步 (推薦, 43 bits)",
                "取消安裝",
                "不啟用同步 (0 bits 本地)");

            if (choice == 1)
            {
                return;
            }

            bool enableSync = (choice == 0);

            MinitoOSCPoseReceiver existing = avatar.GetComponentInChildren<MinitoOSCPoseReceiver>(true);
            GameObject hostObj;
            if (existing != null)
            {
                hostObj = existing.gameObject;
                Undo.RecordObject(existing, "Configure Minito_OSCPOSE");
                existing.enableParameterSync = enableSync;
                existing.includeFingerMuscles = true;
                existing.installExpressionMenu = true;
            }
            else
            {
                hostObj = new GameObject("Minito_OSCPOSE");
                Undo.RegisterCreatedObjectUndo(hostObj, "Install Minito_OSCPOSE");
                hostObj.transform.SetParent(avatar.transform, false);
                var receiver = hostObj.AddComponent<MinitoOSCPoseReceiver>();
                receiver.enableParameterSync = enableSync;
                receiver.tdmBusCount = 2;
                receiver.includeFingerMuscles = true;
                receiver.installExpressionMenu = true;
            }

            Selection.activeGameObject = hostObj;
            EditorGUIUtility.PingObject(hostObj);
        }

        [MenuItem("Tools/Minito_OSCPOSE/將 Project 選取的動畫或資料夾匯出至 AvaterPose...", priority = 25)]
        public static void ExportSelectedClipsToAvaterPose()
        {
            string destRoot = EditorUtility.SaveFolderPanel(
                "選擇發送端所在的 AvaterPose 資料夾",
                Application.dataPath,
                "AvaterPose");

            if (string.IsNullOrEmpty(destRoot))
            {
                return;
            }

            var channels = MinitoMuscleMap.GetActiveMuscleChannels(true);
            var attrToChannel = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var ch in channels)
            {
                attrToChannel[ch.AnimatorAttr] = ch.AnimatorAttr;
                attrToChannel[ch.MuscleName] = ch.AnimatorAttr;
            }
            string[] rootAttrs = { "RootT.x", "RootT.y", "RootT.z", "RootQ.x", "RootQ.y", "RootQ.z", "RootQ.w" };
            foreach (var ra in rootAttrs)
            {
                attrToChannel[ra] = ra;
            }

            int exportedCount = 0;
            UnityEngine.Object[] selectedAssets = Selection.GetFiltered<UnityEngine.Object>(SelectionMode.DeepAssets);

            foreach (var obj in selectedAssets)
            {
                AnimationClip clip = obj as AnimationClip;
                if (clip == null || clip.name.StartsWith("__preview__"))
                {
                    continue;
                }

                string assetPath = AssetDatabase.GetAssetPath(clip);
                string folderCategory = "Exported_Poses";
                if (!string.IsNullOrEmpty(assetPath))
                {
                    string dir = Path.GetDirectoryName(assetPath)?.Replace("\\", "/") ?? "";
                    string[] parts = dir.Split(new[] { '/' }, StringSplitOptions.RemoveEmptyEntries);
                    if (parts.Length >= 2)
                    {
                        folderCategory = parts[parts.Length - 1];
                    }
                }

                string outDir = Path.Combine(destRoot, folderCategory);
                Directory.CreateDirectory(outDir);

                var bindings = AnimationUtility.GetCurveBindings(clip);
                var sb = new StringBuilder();
                sb.AppendLine("{");
                sb.AppendLine($"  \"name\": \"{clip.name}\",");
                sb.AppendLine($"  \"duration\": {Mathf.Max(0.0167f, clip.length).ToString(System.Globalization.CultureInfo.InvariantCulture)},");
                sb.AppendLine($"  \"sample_rate\": {clip.frameRate.ToString(System.Globalization.CultureInfo.InvariantCulture)},");
                sb.AppendLine("  \"curves\": {");

                bool firstCurve = true;
                foreach (var b in bindings)
                {
                    if (!attrToChannel.TryGetValue(b.propertyName, out var canonicalAttr))
                    {
                        continue;
                    }
                    AnimationCurve curve = AnimationUtility.GetEditorCurve(clip, b);
                    if (curve == null || curve.keys.Length == 0)
                    {
                        continue;
                    }

                    if (!firstCurve)
                    {
                        sb.AppendLine(",");
                    }
                    firstCurve = false;

                    sb.Append($"    \"{canonicalAttr}\": [");
                    for (int k = 0; k < curve.keys.Length; k++)
                    {
                        var kf = curve.keys[k];
                        if (k > 0) sb.Append(", ");
                        float inSlope = (float.IsInfinity(kf.inTangent) || float.IsNaN(kf.inTangent)) ? 0f : kf.inTangent;
                        float outSlope = (float.IsInfinity(kf.outTangent) || float.IsNaN(kf.outTangent)) ? 0f : kf.outTangent;
                        sb.Append(string.Format(
                            System.Globalization.CultureInfo.InvariantCulture,
                            "{{\"time\": {0:F4}, \"value\": {1:F4}, \"in_slope\": {2:F4}, \"out_slope\": {3:F4}}}",
                            kf.time,
                            kf.value,
                            inSlope,
                            outSlope));
                    }
                    sb.Append("]");
                }

                sb.AppendLine();
                sb.AppendLine("  }");
                sb.AppendLine("}");

                string safeName = string.Join("_", clip.name.Split(Path.GetInvalidFileNameChars()));
                string outFile = Path.Combine(outDir, $"{safeName}.json");
                File.WriteAllText(outFile, sb.ToString(), Encoding.UTF8);
                exportedCount++;
            }

            EditorUtility.DisplayDialog(
                "Minito_OSCPOSE 匯出完成",
                $"已成功匯出 {exportedCount} 個動作檔案 (含 RootQ 臥姿旋轉與 RootT 高度) 至:\n{destRoot}\n\n現在可直接在 Python 發送端點擊『重新掃描 AvaterPose』選擇！",
                "確定");
        }
    }

    // ========================================================================
    // NDMF PLUGIN: GENERATES MA PARAMETERS, MENU, FX (TDM) & ACTION (POSE)
    // ========================================================================
    public class MinitoOSCPoseNDMFPlugin : Plugin<MinitoOSCPoseNDMFPlugin>
    {
        public override string QualifiedName => "minito.oscpose.ndmf-plugin";
        public override string DisplayName => "Minito_OSCPOSE (Humanoid TDM, Root Pose & Height Streamer)";

        protected override void Configure()
        {
            InPhase(BuildPhase.Generating)
                .BeforePlugin("nadena.dev.modular-avatar")
                .Run("Generate Minito_OSCPOSE Modular Avatar, FX TDM & Action Pose Setup", ctx =>
                {
                    var receivers = ctx.AvatarRootObject.GetComponentsInChildren<MinitoOSCPoseReceiver>(true);
                    if (receivers == null || receivers.Length == 0)
                    {
                        return;
                    }

                    BuildReceiverForAvatar(ctx, receivers[0]);

                    foreach (var r in receivers)
                    {
                        UnityEngine.Object.DestroyImmediate(r);
                    }
                });
        }

        private static void BuildReceiverForAvatar(BuildContext ctx, MinitoOSCPoseReceiver config)
        {
            GameObject targetObj = config.gameObject;
            var muscleChannels = MinitoMuscleMap.GetActiveMuscleChannels(config.includeFingerMuscles);
            var allTdmIds = MinitoMuscleMap.GetAllTDMChannelIds(config.includeFingerMuscles);
            int busCount = Mathf.Clamp(config.tdmBusCount, 1, 4);

            // 1. Configure ModularAvatarParameters on targetObj
            SetupModularAvatarParameters(targetObj, config, allTdmIds, busCount);

            // 2. Generate FX AnimatorController (TDM Bus Latch Routers + ResetHeight Button Handler)
            AnimatorController fxController = GenerateFXTDMController(ctx, allTdmIds, busCount);
            var fxChild = new GameObject("Minito_OSCPOSE_FX_TDM");
            fxChild.transform.SetParent(targetObj.transform, false);
            var mergeFX = fxChild.AddComponent<ModularAvatarMergeAnimator>();
            mergeFX.animator = fxController;
            mergeFX.layerType = VRCAvatarDescriptor.AnimLayerType.FX;
            mergeFX.pathMode = MergeAnimatorPathMode.Absolute;
            mergeFX.matchAvatarWriteDefaults = false;

            // 3. Generate Action AnimatorController:
            //    - Layer 0 (Override): Unified Root Pose (Pitch Ch 90, Roll Ch 91) + Height (Menu Height + Anim Height Ch 93)
            //      with all 89 muscles set to 0.0f so every clip is a true Humanoid MuscleClip!
            //    - Layers 1..89 (Additive): Pure single-muscle [-1.0, +1.0] layers (no RootT/RootQ curves).
            AnimatorController actionController = GenerateActionPoseController(ctx, config, muscleChannels, allTdmIds);
            var actionChild = new GameObject("Minito_OSCPOSE_Action_Pose");
            actionChild.transform.SetParent(targetObj.transform, false);
            var mergeAction = actionChild.AddComponent<ModularAvatarMergeAnimator>();
            mergeAction.animator = actionController;
            mergeAction.layerType = VRCAvatarDescriptor.AnimLayerType.Action;
            mergeAction.pathMode = MergeAnimatorPathMode.Absolute;
            mergeAction.matchAvatarWriteDefaults = false;

            // 4. Attach ModularAvatarMenuInstaller (Enable, Freeze, Height Radial Puppet & Reset Height Button)
            if (config.installExpressionMenu)
            {
                SetupModularAvatarMenu(ctx, targetObj);
            }
        }

        private static void SetupModularAvatarParameters(
            GameObject targetObj,
            MinitoOSCPoseReceiver config,
            List<int> allTdmIds,
            int busCount)
        {
            var maParams = targetObj.GetComponent<ModularAvatarParameters>();
            if (maParams == null)
            {
                maParams = targetObj.AddComponent<ModularAvatarParameters>();
            }

            bool syncBus = config.enableParameterSync;

            maParams.parameters.Add(new ParameterConfig
            {
                nameOrPrefix = "Minito/OSC/Enable",
                syncType = ParameterSyncType.Bool,
                localOnly = !syncBus,
                saved = config.saveEnableParameter,
                defaultValue = 0f
            });

            maParams.parameters.Add(new ParameterConfig
            {
                nameOrPrefix = "Minito/OSC/Freeze",
                syncType = ParameterSyncType.Bool,
                localOnly = !syncBus,
                saved = false,
                defaultValue = 0f
            });

            // Menu Radial Height parameter: 0.0 = -maxHeight, 0.5 = 0.0m (Neutral), 1.0 = +maxHeight
            maParams.parameters.Add(new ParameterConfig
            {
                nameOrPrefix = "Minito/OSC/Height",
                syncType = ParameterSyncType.Float,
                localOnly = !syncBus,
                saved = false,
                defaultValue = 0.5f
            });

            // Menu Button to reset Height back to 0.5f (0.0m offset)
            maParams.parameters.Add(new ParameterConfig
            {
                nameOrPrefix = "Minito/OSC/ResetHeight",
                syncType = ParameterSyncType.Bool,
                localOnly = !syncBus,
                saved = false,
                defaultValue = 0f
            });

            for (int b = 1; b <= busCount; b++)
            {
                string suffix = (b == 1) ? "" : $"_{b}";
                maParams.parameters.Add(new ParameterConfig
                {
                    nameOrPrefix = $"Minito/OSC/Index{suffix}",
                    syncType = ParameterSyncType.Int,
                    localOnly = !syncBus,
                    saved = false,
                    defaultValue = 0f
                });

                maParams.parameters.Add(new ParameterConfig
                {
                    nameOrPrefix = $"Minito/OSC/Value{suffix}",
                    syncType = ParameterSyncType.Float,
                    localOnly = !syncBus,
                    saved = false,
                    defaultValue = 0f
                });
            }

            foreach (int chId in allTdmIds)
            {
                maParams.parameters.Add(new ParameterConfig
                {
                    nameOrPrefix = $"Minito/Muscle/{chId}",
                    syncType = ParameterSyncType.Float,
                    localOnly = true,
                    saved = false,
                    defaultValue = 0f
                });
            }
        }

        private static void AddSharedControllerParameters(
            AnimatorController controller,
            List<int> allTdmIds,
            int busCount)
        {
            controller.AddParameter("Minito/OSC/Enable", AnimatorControllerParameterType.Bool);
            controller.AddParameter("Minito/OSC/Freeze", AnimatorControllerParameterType.Bool);
            controller.AddParameter(new AnimatorControllerParameter
            {
                name = "Minito/OSC/Height",
                type = AnimatorControllerParameterType.Float,
                defaultFloat = 0.5f
            });
            controller.AddParameter("Minito/OSC/ResetHeight", AnimatorControllerParameterType.Bool);

            for (int b = 1; b <= busCount; b++)
            {
                string suffix = (b == 1) ? "" : $"_{b}";
                controller.AddParameter($"Minito/OSC/Index{suffix}", AnimatorControllerParameterType.Int);
                controller.AddParameter($"Minito/OSC/Value{suffix}", AnimatorControllerParameterType.Float);
            }

            foreach (int chId in allTdmIds)
            {
                controller.AddParameter($"Minito/Muscle/{chId}", AnimatorControllerParameterType.Float);
            }
        }

        // --------------------------------------------------------------------
        // FX Controller: TDM Bus Latch Routers + ResetHeight Handler
        // --------------------------------------------------------------------
        private static AnimatorController GenerateFXTDMController(
            BuildContext ctx,
            List<int> allTdmIds,
            int busCount)
        {
            var controller = new AnimatorController { name = "Minito_OSCPOSE_FX_TDM" };
            AssetDatabase.AddObjectToAsset(controller, ctx.AssetContainer);

            AddSharedControllerParameters(controller, allTdmIds, busCount);

            AnimationClip emptyClip = new AnimationClip { name = "Minito_FX_Empty" };
            emptyClip.SetCurve("__MinitoDummy", typeof(GameObject), "m_IsActive", AnimationCurve.Constant(0f, 1f / 60f, 0f));
            AssetDatabase.AddObjectToAsset(emptyClip, ctx.AssetContainer);

            for (int b = 1; b <= busCount; b++)
            {
                BuildTDMLatchLayer(ctx, controller, allTdmIds, b, emptyClip);
            }

            BuildResetHeightLayer(ctx, controller, emptyClip);

            return controller;
        }

        private static void BuildTDMLatchLayer(
            BuildContext ctx,
            AnimatorController controller,
            List<int> allTdmIds,
            int busIndex,
            AnimationClip emptyClip)
        {
            string suffix = (busIndex == 1) ? "" : $"_{busIndex}";
            string idxParam = $"Minito/OSC/Index{suffix}";
            string valParam = $"Minito/OSC/Value{suffix}";

            var sm = new AnimatorStateMachine { name = $"Minito_OSC_TDM_Bus{busIndex}" };
            AssetDatabase.AddObjectToAsset(sm, ctx.AssetContainer);

            var layer = new AnimatorControllerLayer
            {
                name = sm.name,
                stateMachine = sm,
                defaultWeight = 1.0f,
                blendingMode = AnimatorLayerBlendingMode.Override
            };
            controller.AddLayer(layer);

            var hubState = sm.AddState("TDM_Hub_Wait");
            hubState.motion = emptyClip;
            hubState.writeDefaultValues = false;
            sm.defaultState = hubState;

            foreach (int chId in allTdmIds)
            {
                var latchState = sm.AddState($"Latch_Ch_{chId}");
                latchState.motion = emptyClip;
                latchState.writeDefaultValues = false;

                var driver = latchState.AddStateMachineBehaviour<VRCAvatarParameterDriver>();
                driver.parameters.Add(new VRC_AvatarParameterDriver.Parameter
                {
                    type = VRC_AvatarParameterDriver.ChangeType.Copy,
                    source = valParam,
                    name = $"Minito/Muscle/{chId}"
                });

                var enterTrans = hubState.AddTransition(latchState);
                enterTrans.hasExitTime = false;
                enterTrans.duration = 0f;
                enterTrans.AddCondition(AnimatorConditionMode.If, 0f, "Minito/OSC/Enable");
                enterTrans.AddCondition(AnimatorConditionMode.IfNot, 0f, "Minito/OSC/Freeze");
                enterTrans.AddCondition(AnimatorConditionMode.Equals, chId, idxParam);

                var loopBackTrans = latchState.AddTransition(hubState);
                loopBackTrans.hasExitTime = true;
                loopBackTrans.exitTime = 0f;
                loopBackTrans.duration = 0f;
            }
        }

        private static void BuildResetHeightLayer(
            BuildContext ctx,
            AnimatorController controller,
            AnimationClip emptyClip)
        {
            var sm = new AnimatorStateMachine { name = "Minito_OSC_ResetHeight" };
            AssetDatabase.AddObjectToAsset(sm, ctx.AssetContainer);

            var layer = new AnimatorControllerLayer
            {
                name = sm.name,
                stateMachine = sm,
                defaultWeight = 1.0f,
                blendingMode = AnimatorLayerBlendingMode.Override
            };
            controller.AddLayer(layer);

            var waitState = sm.AddState("Wait_ResetHeight");
            waitState.motion = emptyClip;
            waitState.writeDefaultValues = false;
            sm.defaultState = waitState;

            var doResetState = sm.AddState("Do_ResetHeight_50Pct");
            doResetState.motion = emptyClip;
            doResetState.writeDefaultValues = false;

            var driver = doResetState.AddStateMachineBehaviour<VRCAvatarParameterDriver>();
            driver.parameters.Add(new VRC_AvatarParameterDriver.Parameter
            {
                type = VRC_AvatarParameterDriver.ChangeType.Set,
                name = "Minito/OSC/Height",
                value = 0.5f
            });

            var toReset = waitState.AddTransition(doResetState);
            toReset.hasExitTime = false;
            toReset.duration = 0f;
            toReset.AddCondition(AnimatorConditionMode.If, 0f, "Minito/OSC/ResetHeight");

            var toWait = doResetState.AddTransition(waitState);
            toWait.hasExitTime = false;
            toWait.duration = 0f;
            toWait.AddCondition(AnimatorConditionMode.IfNot, 0f, "Minito/OSC/ResetHeight");
        }

        // --------------------------------------------------------------------
        // Action Controller:
        //   Layer 0 (Override): Unified RootQ (Prone/Lying Pitch & Roll) + RootT.y (Menu & Anim Height)
        //   Layers 1..89 (Additive): Pure Single-Muscle 1D BlendTrees
        // --------------------------------------------------------------------
        private static AnimatorController GenerateActionPoseController(
            BuildContext ctx,
            MinitoOSCPoseReceiver config,
            List<MinitoMuscleMap.MuscleChannel> muscleChannels,
            List<int> allTdmIds)
        {
            var controller = new AnimatorController { name = "Minito_OSCPOSE_Action_Pose" };
            AssetDatabase.AddObjectToAsset(controller, ctx.AssetContainer);

            AddSharedControllerParameters(controller, allTdmIds, 1);

            AnimationClip emptyClip = new AnimationClip { name = "Minito_Action_Empty" };
            emptyClip.SetCurve("__MinitoDummy", typeof(GameObject), "m_IsActive", AnimationCurve.Constant(0f, 1f / 60f, 0f));
            AssetDatabase.AddObjectToAsset(emptyClip, ctx.AssetContainer);

            // Create the Master Neutral Template Clip (all 89 muscles explicitly set to 0.0f)
            AnimationClip neutralTemplateClip = CreateNeutralZeroMuscleClip(ctx, muscleChannels);

            // Layer 0 (Override): Drives RootQ (Prone/Supine Pitch + Side-Lying Roll) AND RootT.y (Menu Height + Anim Height)
            // directly in Override mode so Unity Mecanim applies 100% of the hip rotation and height offset!
            BuildBaseOverrideRootAndHeightLayer(
                ctx,
                controller,
                Mathf.Max(0.5f, config.maxMenuHeightOffset),
                emptyClip,
                neutralTemplateClip);

            // Layers 1..89 (Additive): Each Humanoid muscle adds its [-1.0, +1.0] angle on top of Layer 0
            // without touching RootT or RootQ!
            foreach (var ch in muscleChannels)
            {
                BuildAdditiveSingleMuscleLayer(ctx, controller, ch, emptyClip, neutralTemplateClip);
            }

            return controller;
        }

        private static void ConfigureHumanoidRootBakeSettings(AnimationClip clip, AnimationClip additiveRefClip)
        {
            AnimationClipSettings settings = AnimationUtility.GetAnimationClipSettings(clip);
            settings.loopTime = true;
            settings.loopBlend = true;
            settings.loopBlendOrientation = true;
            settings.loopBlendPositionY = true;
            settings.loopBlendPositionXZ = true;
            settings.keepOriginalOrientation = true;
            settings.keepOriginalPositionY = true;
            settings.keepOriginalPositionXZ = true;
            settings.heightFromFeet = false;
            settings.level = 0.0f;
            settings.cycleOffset = 0.0f;

            if (additiveRefClip != null)
            {
                settings.hasAdditiveReferencePose = true;
                settings.additiveReferencePoseClip = additiveRefClip;
                settings.additiveReferencePoseTime = 0.0f;
            }

            AnimationUtility.SetAnimationClipSettings(clip, settings);
        }

        private static void SetRootTransformCurvesOnClip(AnimationClip clip, Vector3 rootT, Quaternion rootQ)
        {
            ConfigureHumanoidRootBakeSettings(clip, null);

            float dt = 1.0f / 60.0f;
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootT.x"), AnimationCurve.Constant(0f, dt, rootT.x));
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootT.y"), AnimationCurve.Constant(0f, dt, rootT.y));
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootT.z"), AnimationCurve.Constant(0f, dt, rootT.z));

            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootQ.x"), AnimationCurve.Constant(0f, dt, rootQ.x));
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootQ.y"), AnimationCurve.Constant(0f, dt, rootQ.y));
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootQ.z"), AnimationCurve.Constant(0f, dt, rootQ.z));
            AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), "RootQ.w"), AnimationCurve.Constant(0f, dt, rootQ.w));

            // Re-apply settings after SetEditorCurve so Unity preserves level = 0.0f and keepOriginalPositionY = true!
            ConfigureHumanoidRootBakeSettings(clip, null);
        }

        private static AnimationClip CreateNeutralZeroMuscleClip(
            BuildContext ctx,
            List<MinitoMuscleMap.MuscleChannel> channels)
        {
            var clip = new AnimationClip { name = "Minito_Neutral_Zero_AllMuscles" };
            var zeroCurve = AnimationCurve.Constant(0.0f, 1.0f / 60.0f, 0.0f);

            foreach (var ch in channels)
            {
                var binding = EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), ch.AnimatorAttr);
                AnimationUtility.SetEditorCurve(clip, binding, zeroCurve);
            }

            SetRootTransformCurvesOnClip(clip, new Vector3(0f, 1.0f, 0f), Quaternion.identity);
            AssetDatabase.AddObjectToAsset(clip, ctx.AssetContainer);
            return clip;
        }

        /// <summary>
        /// Builds Layer 0 (`AnimatorLayerBlendingMode.Override`), which directly drives:
        /// - Stage 1 (`Simple1D` on `Minito/OSC/Height` [0.0 .. 1.0], 0.5 = 0m): Expression Menu Height Radial Puppet
        /// - Stage 2 (`Simple1D` on `Minito/Muscle/93` [-1.0 .. +1.0], 0.0 = 0m): Animation's own RootT.y offset
        /// - Stage 3 (`2D Freeform Cartesian` on `Minito/Muscle/90` [Pitch X] and `Minito/Muscle/91` [Roll Z]):
        ///   5 Pitch angles (-175°, -90° Supine, 0° Upright, +90° Prone, +175°) × 3 Roll angles (-90°, 0°, +90°).
        /// Because Layer 0 is `Override` and every leaf clip is cloned from `neutralTemplateClip` (having all 89
        /// muscles = 0.0f), Unity compiles every clip as a true Humanoid MuscleClip and applies `RootT.y` & `RootQ` directly!
        /// </summary>
        private static void BuildBaseOverrideRootAndHeightLayer(
            BuildContext ctx,
            AnimatorController controller,
            float maxMenuHeightMeters,
            AnimationClip emptyClip,
            AnimationClip neutralTemplateClip)
        {
            var sm = new AnimatorStateMachine { name = "Minito_OSC_BaseRootPose" };
            AssetDatabase.AddObjectToAsset(sm, ctx.AssetContainer);

            var layer = new AnimatorControllerLayer
            {
                name = sm.name,
                stateMachine = sm,
                defaultWeight = 1.0f,
                blendingMode = AnimatorLayerBlendingMode.Override
            };
            controller.AddLayer(layer);

            // State 1: Released (Action Playable Layer Weight = 0.0, Tracking Restored for APS)
            var releasedState = sm.AddState("Pose_Released_For_APS");
            releasedState.motion = emptyClip;
            releasedState.writeDefaultValues = false;
            sm.defaultState = releasedState;

            var releasePlayable = releasedState.AddStateMachineBehaviour<VRCPlayableLayerControl>();
            releasePlayable.layer = VRC_PlayableLayerControl.BlendableLayer.Action;
            releasePlayable.goalWeight = 0.0f;
            releasePlayable.blendDuration = 0.05f;

            var restoreTracking = releasedState.AddStateMachineBehaviour<VRCAnimatorTrackingControl>();
            restoreTracking.trackingHead = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingLeftHand = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingRightHand = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingHip = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingLeftFoot = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingRightFoot = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingLeftFingers = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingRightFingers = VRC_AnimatorTrackingControl.TrackingType.Tracking;
            restoreTracking.trackingEyes = VRC_AnimatorTrackingControl.TrackingType.NoChange;
            restoreTracking.trackingMouth = VRC_AnimatorTrackingControl.TrackingType.NoChange;

            // Build the 3-Stage Override BlendTree for Height + Root Orientation
            var menuHeightTree = new BlendTree
            {
                name = "Root_MenuHeight_1D",
                blendType = BlendTreeType.Simple1D,
                blendParameter = "Minito/OSC/Height",
                useAutomaticThresholds = false
            };
            AssetDatabase.AddObjectToAsset(menuHeightTree, ctx.AssetContainer);

            float[] menuThresholds = { 0.0f, 1.0f };
            float[] menuDeltas = { -maxMenuHeightMeters, +maxMenuHeightMeters };

            float animMaxMeters = 1.5f;
            float[] animThresholds = { -1.0f, +1.0f };
            float[] animDeltas = { -animMaxMeters, +animMaxMeters };

            for (int mIdx = 0; mIdx < menuThresholds.Length; mIdx++)
            {
                float menuDeltaY = menuDeltas[mIdx];
                var animHeightTree = new BlendTree
                {
                    name = $"Root_AnimHeight_M{mIdx}",
                    blendType = BlendTreeType.Simple1D,
                    blendParameter = $"Minito/Muscle/{MinitoMuscleMap.CHANNEL_ROOT_HEIGHT}",
                    useAutomaticThresholds = false
                };
                AssetDatabase.AddObjectToAsset(animHeightTree, ctx.AssetContainer);

                for (int aIdx = 0; aIdx < animThresholds.Length; aIdx++)
                {
                    float totalTargetY = 1.0f + menuDeltaY + animDeltas[aIdx];
                    BlendTree orient2DTree = CreateOrientation2DBlendTree(
                        ctx,
                        $"Root_Orient2D_M{mIdx}_A{aIdx}",
                        totalTargetY,
                        neutralTemplateClip);

                    animHeightTree.AddChild(orient2DTree, animThresholds[aIdx]);
                }

                menuHeightTree.AddChild(animHeightTree, menuThresholds[mIdx]);
            }

            var activeState = sm.AddState("Pose_Base_Root_Active");
            activeState.motion = menuHeightTree;
            activeState.writeDefaultValues = false;

            var engagePlayable = activeState.AddStateMachineBehaviour<VRCPlayableLayerControl>();
            engagePlayable.layer = VRC_PlayableLayerControl.BlendableLayer.Action;
            engagePlayable.goalWeight = 1.0f;
            engagePlayable.blendDuration = 0.05f;

            var animTracking = activeState.AddStateMachineBehaviour<VRCAnimatorTrackingControl>();
            animTracking.trackingHead = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingLeftHand = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingRightHand = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingHip = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingLeftFoot = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingRightFoot = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingLeftFingers = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingRightFingers = VRC_AnimatorTrackingControl.TrackingType.Animation;
            animTracking.trackingEyes = VRC_AnimatorTrackingControl.TrackingType.NoChange;
            animTracking.trackingMouth = VRC_AnimatorTrackingControl.TrackingType.NoChange;

            var toActive = releasedState.AddTransition(activeState);
            toActive.hasExitTime = false;
            toActive.duration = 0.05f;
            toActive.AddCondition(AnimatorConditionMode.If, 0f, "Minito/OSC/Enable");

            var toReleased = activeState.AddTransition(releasedState);
            toReleased.hasExitTime = false;
            toReleased.duration = 0.05f;
            toReleased.AddCondition(AnimatorConditionMode.IfNot, 0f, "Minito/OSC/Enable");
        }

        private static BlendTree CreateOrientation2DBlendTree(
            BuildContext ctx,
            string treeName,
            float targetRootY,
            AnimationClip neutralTemplateClip)
        {
            var tree2D = new BlendTree
            {
                name = treeName,
                blendType = BlendTreeType.FreeformCartesian2D,
                blendParameter = $"Minito/Muscle/{MinitoMuscleMap.CHANNEL_ROOT_PITCH}",
                blendParameterY = $"Minito/Muscle/{MinitoMuscleMap.CHANNEL_ROOT_ROLL}",
                useAutomaticThresholds = false
            };
            AssetDatabase.AddObjectToAsset(tree2D, ctx.AssetContainer);

            // 5 Pitch points (-175°, -90° Supine, 0° Upright, +90° Prone, +175°)
            float[] pitchParams = { -1.0f, -0.5f, 0.0f, +0.5f, +1.0f };
            float[] pitchAngles = { -175.0f, -90.0f, 0.0f, +90.0f, +175.0f };

            // 3 Roll points (-90° Right Side, 0° Center, +90° Left Side)
            float[] rollParams = { -0.5f, 0.0f, +0.5f };
            float[] rollAngles = { -90.0f, 0.0f, +90.0f };

            var children = new List<ChildMotion>(pitchParams.Length * rollParams.Length);

            for (int pIdx = 0; pIdx < pitchParams.Length; pIdx++)
            {
                for (int rIdx = 0; rIdx < rollParams.Length; rIdx++)
                {
                    // Clone neutralTemplateClip so all 89 muscles are explicitly 0.0f (valid Humanoid MuscleClip!)
                    AnimationClip clip = UnityEngine.Object.Instantiate(neutralTemplateClip);
                    clip.name = $"{treeName}_P{pIdx}_R{rIdx}";

                    Quaternion q = Quaternion.Euler(pitchAngles[pIdx], 0.0f, rollAngles[rIdx]);
                    SetRootTransformCurvesOnClip(clip, new Vector3(0.0f, targetRootY, 0.0f), q);

                    AssetDatabase.AddObjectToAsset(clip, ctx.AssetContainer);

                    children.Add(new ChildMotion
                    {
                        motion = clip,
                        position = new Vector2(pitchParams[pIdx], rollParams[rIdx]),
                        timeScale = 1.0f
                    });
                }
            }

            tree2D.children = children.ToArray();
            return tree2D;
        }

        // --------------------------------------------------------------------
        // Layers 1..89 (Additive): Pure Single-Muscle Layers (No RootT/RootQ!)
        // --------------------------------------------------------------------
        private static void BuildAdditiveSingleMuscleLayer(
            BuildContext ctx,
            AnimatorController controller,
            MinitoMuscleMap.MuscleChannel ch,
            AnimationClip emptyClip,
            AnimationClip neutralZeroClip)
        {
            var sm = new AnimatorStateMachine { name = $"Minito_M{ch.ChannelId}_{ch.MuscleName}" };
            AssetDatabase.AddObjectToAsset(sm, ctx.AssetContainer);

            var layer = new AnimatorControllerLayer
            {
                name = sm.name,
                stateMachine = sm,
                defaultWeight = 1.0f,
                blendingMode = AnimatorLayerBlendingMode.Additive
            };
            controller.AddLayer(layer);

            var releasedState = sm.AddState("Idle_Released");
            releasedState.motion = emptyClip;
            releasedState.writeDefaultValues = false;
            sm.defaultState = releasedState;

            AnimationClip minClip = CreatePureAdditiveMuscleClip(ctx, ch, -1.0f, neutralZeroClip);
            AnimationClip maxClip = CreatePureAdditiveMuscleClip(ctx, ch, +1.0f, neutralZeroClip);

            var muscle1DTree = new BlendTree
            {
                name = $"Blend_M{ch.ChannelId}",
                blendType = BlendTreeType.Simple1D,
                blendParameter = $"Minito/Muscle/{ch.ChannelId}",
                useAutomaticThresholds = false
            };
            AssetDatabase.AddObjectToAsset(muscle1DTree, ctx.AssetContainer);

            muscle1DTree.AddChild(minClip, -1.0f);
            muscle1DTree.AddChild(maxClip, +1.0f);

            var activeState = sm.AddState("Active_Muscle");
            activeState.motion = muscle1DTree;
            activeState.writeDefaultValues = false;

            var toActive = releasedState.AddTransition(activeState);
            toActive.hasExitTime = false;
            toActive.duration = 0.0f;
            toActive.AddCondition(AnimatorConditionMode.If, 0f, "Minito/OSC/Enable");

            var toReleased = activeState.AddTransition(releasedState);
            toReleased.hasExitTime = false;
            toReleased.duration = 0.0f;
            toReleased.AddCondition(AnimatorConditionMode.IfNot, 0f, "Minito/OSC/Enable");
        }

        private static AnimationClip CreatePureAdditiveMuscleClip(
            BuildContext ctx,
            MinitoMuscleMap.MuscleChannel channel,
            float targetValue,
            AnimationClip neutralReferenceClip)
        {
            var clip = new AnimationClip
            {
                name = $"Minito_M{channel.ChannelId}_{(targetValue < 0 ? "Min" : "Max")}"
            };

            // Do NOT set RootT or RootQ here — only bind the single Humanoid Muscle curve!
            var curve = AnimationCurve.Constant(0.0f, 1.0f / 60.0f, targetValue);
            var binding = EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), channel.AnimatorAttr);
            AnimationUtility.SetEditorCurve(clip, binding, curve);

            ConfigureHumanoidRootBakeSettings(clip, neutralReferenceClip);
            AssetDatabase.AddObjectToAsset(clip, ctx.AssetContainer);
            return clip;
        }

        // --------------------------------------------------------------------
        // Modular Avatar Menu (Enable, Freeze, Height Radial Puppet, Reset Height)
        // --------------------------------------------------------------------
        private static void SetupModularAvatarMenu(BuildContext ctx, GameObject targetObj)
        {
            var subMenu = ScriptableObject.CreateInstance<VRCExpressionsMenu>();
            subMenu.name = "Minito_OSCPOSE_SubMenu";
            AssetDatabase.AddObjectToAsset(subMenu, ctx.AssetContainer);

            // 1. Toggle: Enable / Release Pose
            subMenu.controls.Add(new VRCExpressionsMenu.Control
            {
                name = "OSC 動作開關 (Enable)",
                type = VRCExpressionsMenu.Control.ControlType.Toggle,
                parameter = new VRCExpressionsMenu.Control.Parameter { name = "Minito/OSC/Enable" },
                value = 1.0f
            });

            // 2. Toggle: Freeze Stream for Avatar Pose System locking
            subMenu.controls.Add(new VRCExpressionsMenu.Control
            {
                name = "暫停串流 (Freeze/APS鎖定用)",
                type = VRCExpressionsMenu.Control.ControlType.Toggle,
                parameter = new VRCExpressionsMenu.Control.Parameter { name = "Minito/OSC/Freeze" },
                value = 1.0f
            });

            // 3. Radial Puppet: Height Adjustment (0% = -1.5m, 50% = 0m, 100% = +1.5m, like Avatar Pose Library!)
            subMenu.controls.Add(new VRCExpressionsMenu.Control
            {
                name = "高度調整 (Height)",
                type = VRCExpressionsMenu.Control.ControlType.RadialPuppet,
                subParameters = new[]
                {
                    new VRCExpressionsMenu.Control.Parameter { name = "Minito/OSC/Height" }
                }
            });

            // 4. Button: Reset Height to 50% (0.0m)
            subMenu.controls.Add(new VRCExpressionsMenu.Control
            {
                name = "重置高度 (Reset 50%)",
                type = VRCExpressionsMenu.Control.ControlType.Button,
                parameter = new VRCExpressionsMenu.Control.Parameter { name = "Minito/OSC/ResetHeight" },
                value = 1.0f
            });

            var installerContainerMenu = ScriptableObject.CreateInstance<VRCExpressionsMenu>();
            installerContainerMenu.name = "Minito_OSCPOSE_MenuEntry";
            AssetDatabase.AddObjectToAsset(installerContainerMenu, ctx.AssetContainer);

            installerContainerMenu.controls.Add(new VRCExpressionsMenu.Control
            {
                name = "Minito OSC Pose",
                type = VRCExpressionsMenu.Control.ControlType.SubMenu,
                subMenu = subMenu
            });

            var menuInstaller = targetObj.GetComponent<ModularAvatarMenuInstaller>();
            if (menuInstaller == null)
            {
                menuInstaller = targetObj.AddComponent<ModularAvatarMenuInstaller>();
            }
            menuInstaller.menuToAppend = installerContainerMenu;
        }
    }
#endif
}