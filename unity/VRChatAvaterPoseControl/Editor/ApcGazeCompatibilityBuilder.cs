#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using VRC.SDK3.Avatars.Components;
using VRC.SDKBase;
using nadena.dev.modular_avatar.core;
using nadena.dev.ndmf;

namespace APC
{
    internal sealed class APCGazeShapeRoute
    {
        public SkinnedMeshRenderer Renderer;
        public string Up;
        public string Down;
        public string Left;
        public string Right;
    }

    internal sealed class APCGazeDetection
    {
        public bool EyeBones;
        public bool FaceEmo;
        public bool FaceEmoEyeAnimation;
        public bool FaceTracking;
        public bool EyeLookForwarding;
        public bool LumeOptic;
        public readonly List<APCGazeShapeRoute> EyeShapeRoutes =
            new List<APCGazeShapeRoute>();
        public SkinnedMeshRenderer EyeShapeMesh;
        public string ShapeUp;
        public string ShapeDown;
        public string ShapeLeft;
        public string ShapeRight;
        public bool ForceLayerGenerated;
        public bool MmdLayerControlAttached;

        public bool HasEyeShapeRoute => EyeShapeRoutes.Count > 0;

        public bool HasEyeRoute => EyeBones || HasEyeShapeRoute;

        public int ToCapabilityMask()
        {
            int mask = 0;
            if (EyeBones) mask |= APCGazeCapabilities.EyeBones;
            if (FaceEmo) mask |= APCGazeCapabilities.FaceEmo;
            if (FaceEmoEyeAnimation) mask |= APCGazeCapabilities.FaceEmoEyeAnimation;
            if (FaceTracking) mask |= APCGazeCapabilities.FaceTracking;
            if (HasEyeShapeRoute) mask |= APCGazeCapabilities.EyeLookShapes;
            if (EyeLookForwarding) mask |= APCGazeCapabilities.EyeLookForwarding;
            if (ForceLayerGenerated) mask |= APCGazeCapabilities.ForceLayer;
            if (MmdLayerControlAttached) mask |= APCGazeCapabilities.MmdLayerControl;
            if (LumeOptic) mask |= APCGazeCapabilities.LumeOptic;
            return mask;
        }
    }

    internal static class APCGazeCompatibilityBuilder
    {
        private const int GazeOverrideLayerPriority = 100;
        private const string ForceParameter = "APC/Gaze/Force";
        private const string PitchParameter = "APC/Gaze/Pitch";
        private const string YawParameter = "APC/Gaze/Yaw";
        private const string LumeParameter = "APC/Gaze/LumeOptic";

        internal static APCGazeDetection Detect(
            BuildContext ctx,
            AvatarPoseControlReceiver receiver)
        {
            APCGazeDetection result = InspectAvatar(
                ctx.AvatarDescriptor,
                ctx.AvatarRootObject,
                receiver.enableGazeCompatibility);
            ApplyShapeOverrides(result, receiver);
            return result;
        }

        internal static APCGazeDetection InspectAvatar(
            VRCAvatarDescriptor descriptor,
            GameObject root,
            bool enableGazeCompatibility)
        {
            var result = new APCGazeDetection();
            if (!enableGazeCompatibility || descriptor == null || root == null)
            {
                return result;
            }

            Animator animator = descriptor.GetComponent<Animator>();
            result.EyeBones =
                animator != null &&
                animator.avatar != null &&
                animator.isHuman &&
                animator.GetBoneTransform(HumanBodyBones.LeftEye) != null &&
                animator.GetBoneTransform(HumanBodyBones.RightEye) != null;

            List<AnimatorController> fxControllers = CollectFxControllers(descriptor, root);
            result.FaceEmo = HasFaceEmoMarker(root) ||
                fxControllers.Any(HasFaceEmoParameters);
            result.FaceEmoEyeAnimation =
                result.FaceEmo && fxControllers.Any(HasEyeAnimationState);
            result.FaceTracking = DetectFaceTracking(descriptor);
            result.EyeLookForwarding = DetectEyeLookForwarding(descriptor);
            DetectEyeLookShapeRoute(root, result);
            return result;
        }

        internal static bool ShouldGenerateOverride(
            AvatarPoseControlReceiver receiver,
            APCGazeDetection detection)
        {
            return ShouldGenerateOverride(
                receiver != null && receiver.enableGazeCompatibility,
                receiver != null && receiver.alwaysGenerateGazeOverrideLayer,
                detection);
        }

        internal static bool ShouldGenerateOverride(
            bool enableGazeCompatibility,
            bool alwaysGenerateGazeOverrideLayer,
            APCGazeDetection detection)
        {
            return enableGazeCompatibility &&
                detection.HasEyeRoute &&
                (alwaysGenerateGazeOverrideLayer || detection.HasEyeShapeRoute);
        }

        internal static bool Build(
            BuildContext ctx,
            GameObject targetObj,
            AvatarPoseControlReceiver receiver,
            APCGazeDetection detection)
        {
            if (!ShouldGenerateOverride(receiver, detection))
            {
                return false;
            }

            var controller = new AnimatorController
            {
                name = "APC_Gaze_Override"
            };
            AssetDatabase.AddObjectToAsset(controller, ctx.AssetContainer);
            controller.AddParameter(ForceParameter, AnimatorControllerParameterType.Bool);
            controller.AddParameter(LumeParameter, AnimatorControllerParameterType.Bool);
            controller.AddParameter(new AnimatorControllerParameter
            {
                name = PitchParameter,
                type = AnimatorControllerParameterType.Float,
                defaultFloat = 0f
            });
            controller.AddParameter(new AnimatorControllerParameter
            {
                name = YawParameter,
                type = AnimatorControllerParameterType.Float,
                defaultFloat = 0f
            });

            AnimationClip emptyClip = CreateEmptyClip(ctx);
            BuildOverrideLayer(
                ctx,
                controller,
                receiver,
                detection,
                "APC_Gaze_Override_Values",
                true,
                true);
            if (!BuildWeightControlLayer(
                ctx,
                controller,
                receiver,
                emptyClip,
                "APC_Gaze_Override_Weight",
                ForceParameter,
                0,
                "Force"))
            {
                Debug.LogWarning(
                    "[APC] VRC_AnimatorLayerControl could not be created by this " +
                    "VRC SDK. The optional gaze override was skipped; native OSC eye look " +
                    "remains available."
                );
                try
                {
                    AssetDatabase.RemoveObjectFromAsset(controller);
                }
                catch (Exception)
                {
                    // The unused controller may not have been persisted yet.
                }
                UnityEngine.Object.DestroyImmediate(controller);
                return false;
            }
            if (detection.HasEyeShapeRoute)
            {
                BuildOverrideLayer(
                    ctx,
                    controller,
                    receiver,
                    detection,
                    "APC_Gaze_Lume_Values",
                    false,
                    true);
                if (!BuildWeightControlLayer(
                    ctx,
                    controller,
                    receiver,
                    emptyClip,
                    "APC_Gaze_Lume_Weight",
                    LumeParameter,
                    2,
                    "Lume Optic"))
                {
                    Debug.LogWarning(
                        "[APC] Lume Optic layer control could not be created. " +
                        "The developer Lume switch will have no effect."
                    );
                }
            }

            GameObject mergeChild = new GameObject("APC_Gaze_Override");
            mergeChild.transform.SetParent(targetObj.transform, false);
            var merge = mergeChild.AddComponent<ModularAvatarMergeAnimator>();
            merge.animator = controller;
            merge.layerType = VRCAvatarDescriptor.AnimLayerType.FX;
            merge.pathMode = MergeAnimatorPathMode.Absolute;
            merge.matchAvatarWriteDefaults = false;
            merge.layerPriority = GazeOverrideLayerPriority;

            detection.ForceLayerGenerated = true;
            detection.MmdLayerControlAttached =
                receiver.disableGazeOverrideInMmdWorlds;
            return true;
        }

        private static void BuildOverrideLayer(
            BuildContext ctx,
            AnimatorController controller,
            AvatarPoseControlReceiver receiver,
            APCGazeDetection detection,
            string name,
            bool includeEyeBones,
            bool includeEyeShapes)
        {
            var stateMachine = new AnimatorStateMachine
            {
                name = name
            };
            AssetDatabase.AddObjectToAsset(stateMachine, ctx.AssetContainer);
            var layer = new AnimatorControllerLayer
            {
                name = stateMachine.name,
                stateMachine = stateMachine,
                defaultWeight = 0f,
                blendingMode = AnimatorLayerBlendingMode.Override
            };
            controller.AddLayer(layer);

            var tree = new BlendTree
            {
                name = name + "_2D",
                blendType = BlendTreeType.FreeformCartesian2D,
                blendParameter = PitchParameter,
                blendParameterY = YawParameter,
                useAutomaticThresholds = false
            };
            AssetDatabase.AddObjectToAsset(tree, ctx.AssetContainer);

            float[] pitchValues = { -1f, 0f, 1f };
            float[] yawValues = { -1f, 0f, 1f };
            foreach (float pitch in pitchValues)
            {
                foreach (float yaw in yawValues)
                {
                    AnimationClip clip = CreateGazeClip(
                        ctx,
                        receiver,
                        detection,
                        pitch,
                        yaw,
                        includeEyeBones,
                        includeEyeShapes);
                    // blendParameter is Pitch (X) and blendParameterY is Yaw (Y).
                    tree.AddChild(clip, new Vector2(pitch, yaw));
                }
            }

            var state = stateMachine.AddState(name + "_Active");
            state.motion = tree;
            state.writeDefaultValues = false;
            stateMachine.defaultState = state;
            AttachMmdControl(ctx, layer, receiver);
        }

        private static bool BuildWeightControlLayer(
            BuildContext ctx,
            AnimatorController controller,
            AvatarPoseControlReceiver receiver,
            AnimationClip emptyClip,
            string name,
            string parameter,
            int controlledLayer,
            string label)
        {
            var stateMachine = new AnimatorStateMachine
            {
                name = name
            };
            AssetDatabase.AddObjectToAsset(stateMachine, ctx.AssetContainer);
            var layer = new AnimatorControllerLayer
            {
                name = stateMachine.name,
                stateMachine = stateMachine,
                defaultWeight = 1f,
                blendingMode = AnimatorLayerBlendingMode.Override
            };
            controller.AddLayer(layer);

            var released = stateMachine.AddState(name + "_Off");
            released.motion = emptyClip;
            released.writeDefaultValues = false;
            stateMachine.defaultState = released;
            if (!AddLayerWeight(released, 0f, controlledLayer, label))
            {
                return false;
            }

            var active = stateMachine.AddState(name + "_On");
            active.motion = emptyClip;
            active.writeDefaultValues = false;
            if (!AddLayerWeight(active, 1f, controlledLayer, label))
            {
                return false;
            }

            AnimatorStateTransition enable = released.AddTransition(active);
            enable.hasExitTime = false;
            enable.duration = 0f;
            enable.AddCondition(AnimatorConditionMode.If, 0f, parameter);

            AnimatorStateTransition disable = active.AddTransition(released);
            disable.hasExitTime = false;
            disable.duration = 0f;
            disable.AddCondition(AnimatorConditionMode.IfNot, 0f, parameter);
            AttachMmdControl(ctx, layer, receiver);
            return true;
        }

        private static bool AddLayerWeight(
            AnimatorState state,
            float weight,
            int controlledLayer,
            string label)
        {
            // In current VRC SDKs the C# type is abstract; Unity creates a hidden
            // concrete serialized instance through the non-generic API.
            StateMachineBehaviour behaviour;
            try
            {
                behaviour = state.AddStateMachineBehaviour<VRCAnimatorLayerControl>();
            }
            catch (Exception exception)
            {
                Debug.LogWarning(
                    "[APC] Could not add VRC Animator Layer Control: " +
                    exception.Message
                );
                return false;
            }
            var control = behaviour as VRC_AnimatorLayerControl;
            if (control == null)
            {
                return false;
            }
            control.playable = VRC_AnimatorLayerControl.BlendableLayer.FX;
            control.layer = controlledLayer;
            control.goalWeight = weight;
            control.blendDuration = 0.05f;
            control.debugString = $"APC {label} weight {weight:0.0}";
            return true;
        }

        private static AnimationClip CreateGazeClip(
            BuildContext ctx,
            AvatarPoseControlReceiver receiver,
            APCGazeDetection detection,
            float pitch,
            float yaw,
            bool includeEyeBones,
            bool includeEyeShapes)
        {
            float signedPitch = receiver.invertGazeVertical ? -pitch : pitch;
            float signedYaw = receiver.invertGazeHorizontal ? -yaw : yaw;
            var clip = new AnimationClip
            {
                name = $"APC_Gaze_P{signedPitch:+0;-0;0}_Y{signedYaw:+0;-0;0}"
            };
            AnimationCurve constantPitch = AnimationCurve.Constant(0f, 1f / 60f, signedPitch);
            AnimationCurve constantYaw = AnimationCurve.Constant(0f, 1f / 60f, signedYaw);

            if (includeEyeBones && detection.EyeBones)
            {
                // Positive Down-Up looks down. Looking left requires opposite In-Out
                // muscle signs for the left and right eyes.
                SetAnimatorCurve(clip, "Left Eye Down-Up", constantPitch);
                SetAnimatorCurve(clip, "Right Eye Down-Up", constantPitch);
                SetAnimatorCurve(
                    clip,
                    "Left Eye In-Out",
                    AnimationCurve.Constant(0f, 1f / 60f, -signedYaw));
                SetAnimatorCurve(
                    clip,
                    "Right Eye In-Out",
                    AnimationCurve.Constant(0f, 1f / 60f, signedYaw));
            }

            if (includeEyeShapes && detection.HasEyeShapeRoute)
            {
                foreach (APCGazeShapeRoute route in detection.EyeShapeRoutes)
                {
                    if (route.Renderer == null)
                    {
                        continue;
                    }
                    string meshPath = AnimationUtility.CalculateTransformPath(
                        route.Renderer.transform,
                        ctx.AvatarDescriptor.transform);
                    SetShapeCurve(clip, meshPath, route.Up, Mathf.Max(0f, -signedPitch));
                    SetShapeCurve(clip, meshPath, route.Down, Mathf.Max(0f, signedPitch));
                    SetShapeCurve(clip, meshPath, route.Left, Mathf.Max(0f, -signedYaw));
                    SetShapeCurve(clip, meshPath, route.Right, Mathf.Max(0f, signedYaw));
                }
            }

            AssetDatabase.AddObjectToAsset(clip, ctx.AssetContainer);
            return clip;
        }

        private static void SetAnimatorCurve(
            AnimationClip clip,
            string attribute,
            AnimationCurve curve)
        {
            AnimationUtility.SetEditorCurve(
                clip,
                EditorCurveBinding.FloatCurve(string.Empty, typeof(Animator), attribute),
                curve);
        }

        private static void SetShapeCurve(
            AnimationClip clip,
            string meshPath,
            string shapeName,
            float normalizedWeight)
        {
            if (string.IsNullOrEmpty(shapeName))
            {
                return;
            }
            AnimationUtility.SetEditorCurve(
                clip,
                EditorCurveBinding.FloatCurve(
                    meshPath,
                    typeof(SkinnedMeshRenderer),
                    "blendShape." + shapeName),
                AnimationCurve.Constant(0f, 1f / 60f, normalizedWeight * 100f));
        }

        private static AnimationClip CreateEmptyClip(BuildContext ctx)
        {
            var clip = new AnimationClip { name = "APC_Gaze_Empty" };
            clip.SetCurve(
                "__APCGazeDummy",
                typeof(GameObject),
                "m_IsActive",
                AnimationCurve.Constant(0f, 1f / 60f, 0f));
            AssetDatabase.AddObjectToAsset(clip, ctx.AssetContainer);
            return clip;
        }

        private static void AttachMmdControl(
            BuildContext ctx,
            AnimatorControllerLayer layer,
            AvatarPoseControlReceiver receiver)
        {
            if (!receiver.disableGazeOverrideInMmdWorlds)
            {
                return;
            }
            var control = ScriptableObject.CreateInstance<ModularAvatarMMDLayerControl>();
            control.DisableInMMDMode = true;
            control.name = "APC_Gaze_Disable_In_MMD";
            AssetDatabase.AddObjectToAsset(control, ctx.AssetContainer);
            var behaviours = layer.stateMachine.behaviours?.ToList()
                ?? new List<StateMachineBehaviour>();
            behaviours.Add(control);
            layer.stateMachine.behaviours = behaviours.ToArray();
        }

        private static List<AnimatorController> CollectFxControllers(
            VRCAvatarDescriptor descriptor,
            GameObject root)
        {
            var controllers = new HashSet<AnimatorController>();
            if (descriptor != null)
            {
                foreach (var layer in descriptor.baseAnimationLayers)
                {
                    if (layer.type == VRCAvatarDescriptor.AnimLayerType.FX &&
                        layer.animatorController is AnimatorController controller)
                    {
                        controllers.Add(controller);
                    }
                }
            }
            foreach (var merge in root
                .GetComponentsInChildren<ModularAvatarMergeAnimator>(true))
            {
                if (merge.layerType == VRCAvatarDescriptor.AnimLayerType.FX &&
                    merge.animator is AnimatorController controller)
                {
                    controllers.Add(controller);
                }
            }
            return controllers.ToList();
        }

        private static bool HasFaceEmoMarker(GameObject root)
        {
            foreach (Transform transform in root.GetComponentsInChildren<Transform>(true))
            {
                if (transform.name.IndexOf("FaceEmo", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    return true;
                }
            }
            return false;
        }

        private static bool HasFaceEmoParameters(AnimatorController controller)
        {
            foreach (var parameter in controller.parameters)
            {
                if (parameter.name == "EM_EMOTE_PATTERN" ||
                    parameter.name == "SYNC_EM_EMOTE")
                {
                    return true;
                }
            }
            return false;
        }

        private static bool HasEyeAnimationState(AnimatorController controller)
        {
            foreach (var layer in controller.layers)
            {
                if (HasEyeAnimationState(layer.stateMachine))
                {
                    return true;
                }
            }
            return false;
        }

        private static bool HasEyeAnimationState(AnimatorStateMachine stateMachine)
        {
            if (stateMachine == null)
            {
                return false;
            }
            foreach (var child in stateMachine.stateMachines)
            {
                if (HasEyeAnimationState(child.stateMachine))
                {
                    return true;
                }
            }
            foreach (var childState in stateMachine.states)
            {
                if (childState.state == null || childState.state.behaviours == null)
                {
                    continue;
                }
                foreach (var behaviour in childState.state.behaviours)
                {
                    if (behaviour is VRC_AnimatorTrackingControl tracking &&
                        tracking.trackingEyes ==
                        VRC_AnimatorTrackingControl.TrackingType.Animation)
                    {
                        return true;
                    }
                }
            }
            foreach (var behaviour in stateMachine.behaviours ?? Array.Empty<StateMachineBehaviour>())
            {
                if (behaviour is VRC_AnimatorTrackingControl tracking &&
                    tracking.trackingEyes ==
                    VRC_AnimatorTrackingControl.TrackingType.Animation)
                {
                    return true;
                }
            }
            return false;
        }

        private static bool DetectFaceTracking(VRCAvatarDescriptor descriptor)
        {
            if (descriptor == null)
            {
                return false;
            }
            var serialized = new SerializedObject(descriptor);
            SerializedProperty property = serialized.GetIterator();
            while (property.Next(true))
            {
                string normalized = NormalizePropertyName(property.name);
                if ((normalized == "enablefacetracking" ||
                     normalized == "facetrackingenabled") &&
                    property.propertyType == SerializedPropertyType.Boolean &&
                    property.boolValue)
                {
                    return true;
                }
            }
            return false;
        }

        private static bool DetectEyeLookForwarding(VRCAvatarDescriptor descriptor)
        {
            if (descriptor == null)
            {
                return false;
            }
            var serialized = new SerializedObject(descriptor);
            SerializedProperty property = serialized.GetIterator();
            while (property.Next(true))
            {
                if (property.propertyType != SerializedPropertyType.Boolean ||
                    !property.boolValue)
                {
                    continue;
                }
                string normalized = NormalizePropertyName(property.name);
                if (normalized.Contains("automaticeyelook") ||
                    normalized.Contains("forwardeyelook") ||
                    normalized.Contains("eyelooktofacetracking"))
                {
                    return true;
                }
            }
            return false;
        }

        private static string NormalizePropertyName(string value) =>
            (value ?? string.Empty).Replace("_", string.Empty)
                .Replace(" ", string.Empty)
                .ToLowerInvariant();

        private static void DetectEyeLookShapeRoute(
            GameObject root,
            APCGazeDetection result)
        {
            result.EyeShapeRoutes.Clear();
            foreach (var renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Mesh mesh = renderer.sharedMesh;
                if (mesh == null)
                {
                    continue;
                }
                string up = FindShapeAny(mesh, "eye_look_up", "up", "eye_position_up");
                string down = FindShapeAny(
                    mesh,
                    "eye_look_down",
                    "eye_down",
                    "down",
                    "eye_position_down");
                string left = FindShapeAny(mesh, "eye_look_left", "left");
                string right = FindShapeAny(mesh, "eye_look_right", "right");
                if (string.IsNullOrEmpty(up) ||
                    string.IsNullOrEmpty(down) ||
                    string.IsNullOrEmpty(left) ||
                    string.IsNullOrEmpty(right))
                {
                    continue;
                }
                var route = new APCGazeShapeRoute
                {
                    Renderer = renderer,
                    Up = up,
                    Down = down,
                    Left = left,
                    Right = right,
                };
                result.EyeShapeRoutes.Add(route);
                if (result.EyeShapeMesh == null ||
                    IsLumeShape(up) &&
                    IsLumeShape(down) &&
                    IsLumeShape(left) &&
                    IsLumeShape(right))
                {
                    result.EyeShapeMesh = renderer;
                    result.ShapeUp = up;
                    result.ShapeDown = down;
                    result.ShapeLeft = left;
                    result.ShapeRight = right;
                }
                result.LumeOptic |=
                    IsLumeShape(up) &&
                    IsLumeShape(down) &&
                    IsLumeShape(left) &&
                    IsLumeShape(right);
            }
            if (result.EyeShapeRoutes.Count == 0)
            {
                result.EyeShapeMesh = null;
                result.ShapeUp = null;
                result.ShapeDown = null;
                result.ShapeLeft = null;
                result.ShapeRight = null;
                result.LumeOptic = false;
            }
        }

        private static string FindShapeAny(Mesh mesh, params string[] candidates)
        {
            for (int i = 0; i < mesh.blendShapeCount; i++)
            {
                string name = mesh.GetBlendShapeName(i);
                if (candidates.Any(candidate =>
                    string.Equals(name, candidate, StringComparison.OrdinalIgnoreCase)))
                {
                    return name;
                }
            }
            return null;
        }

        private static bool IsLumeShape(string name) =>
            !string.IsNullOrEmpty(name) &&
            name.IndexOf("eye_look_", StringComparison.OrdinalIgnoreCase) >= 0;

        private static void ApplyShapeOverrides(
            APCGazeDetection result,
            AvatarPoseControlReceiver receiver)
        {
            if (receiver == null || receiver.gazeEyeShapeMesh == null)
            {
                return;
            }
            Mesh mesh = receiver.gazeEyeShapeMesh.sharedMesh;
            if (mesh == null)
            {
                return;
            }
            string up = FindShapeOrConfigured(
                mesh,
                receiver.gazeShapeUp,
                "eye_look_up",
                "up",
                "eye_position_up");
            string down = FindShapeOrConfigured(
                mesh,
                receiver.gazeShapeDown,
                "eye_look_down",
                "eye_down",
                "down",
                "eye_position_down");
            string left = FindShapeOrConfigured(
                mesh,
                receiver.gazeShapeLeft,
                "eye_look_left",
                "left");
            string right = FindShapeOrConfigured(
                mesh,
                receiver.gazeShapeRight,
                "eye_look_right",
                "right");
            if (up == null || down == null || left == null || right == null)
            {
                return;
            }
            result.EyeShapeMesh = receiver.gazeEyeShapeMesh;
            result.ShapeUp = up;
            result.ShapeDown = down;
            result.ShapeLeft = left;
            result.ShapeRight = right;
            result.LumeOptic |=
                IsLumeShape(up) &&
                IsLumeShape(down) &&
                IsLumeShape(left) &&
                IsLumeShape(right);
            result.EyeShapeRoutes.RemoveAll(route =>
                route.Renderer == receiver.gazeEyeShapeMesh);
            result.EyeShapeRoutes.Add(new APCGazeShapeRoute
            {
                Renderer = receiver.gazeEyeShapeMesh,
                Up = up,
                Down = down,
                Left = left,
                Right = right,
            });
        }

        private static string FindShapeOrConfigured(
            Mesh mesh,
            string configured,
            params string[] fallbacks)
        {
            for (int i = 0; i < mesh.blendShapeCount; i++)
            {
                string name = mesh.GetBlendShapeName(i);
                if ((!string.IsNullOrEmpty(configured) &&
                     string.Equals(
                         name,
                         configured,
                         StringComparison.OrdinalIgnoreCase)) ||
                    fallbacks.Any(fallback =>
                        string.Equals(
                            name,
                            fallback,
                            StringComparison.OrdinalIgnoreCase)))
                {
                    return name;
                }
            }
            return null;
        }
    }
}
#endif
