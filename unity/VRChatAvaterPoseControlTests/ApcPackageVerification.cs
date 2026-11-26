#if UNITY_EDITOR
using System;
using System.Linq;
using nadena.dev.modular_avatar.core;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using VRC.SDK3.Avatars.Components;
using VRC.SDK3.Avatars.ScriptableObjects;

namespace APC.Tests
{
    public static class APCPackageVerification
    {
        private const string VerificationAssetFolder =
            "Assets/APC_Verification";
        private const string PrefabPath =
            "Assets/VRChatAvaterPoseControl/Runtime/Prefabs/APC.prefab";

        public static void Run()
        {
            GameObject avatar = null;
            try
            {
                GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(
                    PrefabPath
                );
                Assert(prefab != null, "APC.prefab is missing");
                Assert(
                    prefab.GetComponent<AvatarPoseControlReceiver>() != null,
                    "prefab does not contain AvatarPoseControlReceiver"
                );

                AssetDatabase.DeleteAsset(VerificationAssetFolder);
                AssetDatabase.CreateFolder("Assets", "APC_Verification");

                avatar = new GameObject("SyntheticAPCAvatar");
                VRCAvatarDescriptor descriptor =
                    avatar.AddComponent<VRCAvatarDescriptor>();
                AnimatorController sourceFx = CreateController("SourceFX");
                AnimatorController sourceAction = CreateController("SourceAction");
                InitializeAnimationLayers(
                    descriptor,
                    sourceFx,
                    sourceAction
                );
                Animator animator = avatar.AddComponent<Animator>();
                animator.runtimeAnimatorController = sourceFx;

                descriptor.expressionParameters =
                    ScriptableObject.CreateInstance<VRCExpressionParameters>();
                descriptor.expressionParameters.parameters =
                    Array.Empty<VRCExpressionParameters.Parameter>();
                AssetDatabase.CreateAsset(
                    descriptor.expressionParameters,
                    VerificationAssetFolder + "/Expressions.asset"
                );
                descriptor.expressionsMenu =
                    ScriptableObject.CreateInstance<VRCExpressionsMenu>();
                descriptor.expressionsMenu.controls.Clear();
                AssetDatabase.CreateAsset(
                    descriptor.expressionsMenu,
                    VerificationAssetFolder + "/Menu.asset"
                );

                GameObject instance = PrefabUtility.InstantiatePrefab(
                    prefab,
                    avatar.transform
                ) as GameObject;
                Assert(instance != null, "prefab could not be instantiated");
                instance.name = "APC";
                Assert(
                    PrefabUtility.IsPartOfPrefabInstance(instance),
                    "installed APC object is not a linked prefab instance"
                );
                Assert(
                    PrefabUtility.GetCorrespondingObjectFromSource(instance)
                    == prefab,
                    "installed APC object points to the wrong prefab"
                );
                PrefabUtility.UnpackPrefabInstance(
                    instance,
                    PrefabUnpackMode.Completely,
                    InteractionMode.AutomatedAction
                );
                AddSyntheticLumeMesh(avatar);

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                Assert(
                    avatar.GetComponentInChildren<AvatarPoseControlReceiver>(true)
                    == null,
                    "NDMF did not remove the APC marker component"
                );
                VRCAvatarDescriptor processed =
                    avatar.GetComponent<VRCAvatarDescriptor>();
                VRCExpressionParameters processedParameters =
                    processed.expressionParameters;
                Assert(
                    processedParameters != null &&
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "APC/OSC/Enable"
                    ),
                    "Modular Avatar did not install APC/OSC/Enable"
                );
                Assert(
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/Caps"
                    ),
                    "Modular Avatar did not install APC/Gaze/Caps"
                );
                Assert(
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/Force" &&
                        !parameter.networkSynced
                    ),
                    "APC/Gaze/Force must be local-only"
                );
                Assert(
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/Probe" &&
                        !parameter.networkSynced
                    ),
                    "APC/Gaze/Probe must be local-only"
                );
                Assert(
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/LumeOptic" &&
                        !parameter.networkSynced
                    ),
                    "Lume Optic developer switch must be local-only"
                );

                AnimatorController processedFx = processed.baseAnimationLayers
                    .First(layer =>
                        layer.type == VRCAvatarDescriptor.AnimLayerType.FX
                    )
                    .animatorController as AnimatorController;
                AnimatorController processedAction = processed.baseAnimationLayers
                    .First(layer =>
                        layer.type == VRCAvatarDescriptor.AnimLayerType.Action
                    )
                    .animatorController as AnimatorController;
                Assert(
                    processedFx != null &&
                    processedFx.layers.Any(layer =>
                        layer.name.StartsWith("APC_OSC_TDM_Bus")
                    ),
                    "Modular Avatar did not merge the APC FX layers"
                );
                Assert(
                    processedFx.layers.Any(layer =>
                        layer.name == "APC_Gaze_Capability_Probe"
                    ),
                    "Modular Avatar did not merge the gaze capability probe layer"
                );
                Assert(
                    processedFx.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/Probe"
                    ),
                    "The gaze capability probe parameter is missing from FX"
                );
                Assert(
                    processedFx.layers.Any(layer =>
                        layer.name == "APC_Gaze_Lume_Values"
                    ) &&
                    processedFx.layers.Any(layer =>
                        layer.name == "APC_Gaze_Lume_Weight"
                    ),
                    "Lume Optic shape-only layers were not generated"
                );
                Assert(
                    processedFx.parameters.Any(parameter =>
                        parameter.name == "APC/Gaze/LumeOptic"
                    ),
                    "The Lume Optic animator parameter is missing from FX"
                );
                AnimatorControllerLayer overrideLayer = processedFx.layers
                    .First(layer => layer.name == "APC_Gaze_Override_Values");
                var gazeTree = overrideLayer.stateMachine.defaultState.motion
                    as BlendTree;
                Assert(gazeTree != null, "Gaze override blend tree is missing");
                Assert(
                    gazeTree.blendParameter == "APC/Gaze/Pitch" &&
                    gazeTree.blendParameterY == "APC/Gaze/Yaw",
                    "Gaze blend-tree parameter axes are incorrect"
                );
                ChildMotion yawRight = gazeTree.children.First(child =>
                    HasPositiveShapeCurve(child.motion, "eye_look_right")
                );
                ChildMotion pitchDown = gazeTree.children.First(child =>
                    HasPositiveShapeCurve(child.motion, "eye_look_down")
                );
                var yawClip = yawRight.motion as AnimationClip;
                Assert(yawClip != null, "Yaw blend-tree clip is missing");
                int yawShapeCurves = AnimationUtility
                    .GetCurveBindings(yawClip)
                    .Count(binding =>
                        binding.propertyName == "blendShape.eye_look_right"
                    );
                Assert(
                    yawShapeCurves >= 2,
                    "Lume source and MA Blendshape Sync target must both be animated"
                );
                Assert(
                    processedAction != null &&
                    processedAction.layers.Any(layer =>
                        layer.name == "APC_OSC_BaseRootPose"
                    ),
                    "Modular Avatar did not merge the APC Action layers"
                );
                Assert(
                    processed.expressionsMenu != null &&
                    processed.expressionsMenu.controls.Any(control =>
                        control.name == "APC"
                    ),
                    "Modular Avatar did not install the APC menu"
                );

                Debug.Log("APC_UNITYPACKAGE_VERIFICATION_OK");
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                throw;
            }
            finally
            {
                if (avatar != null)
                {
                    UnityEngine.Object.DestroyImmediate(avatar);
                }
                AssetDatabase.DeleteAsset(VerificationAssetFolder);
            }
        }

        private static void InitializeAnimationLayers(
            VRCAvatarDescriptor descriptor,
            AnimatorController fx,
            AnimatorController action
        )
        {
            descriptor.customizeAnimationLayers = true;
            descriptor.specialAnimationLayers =
                Array.Empty<VRCAvatarDescriptor.CustomAnimLayer>();
            descriptor.baseAnimationLayers =
                new[]
                {
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Base),
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Additive),
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Gesture),
                    new VRCAvatarDescriptor.CustomAnimLayer
                    {
                        type = VRCAvatarDescriptor.AnimLayerType.Action,
                        isDefault = false,
                        animatorController = action,
                    },
                    new VRCAvatarDescriptor.CustomAnimLayer
                    {
                        type = VRCAvatarDescriptor.AnimLayerType.FX,
                        isDefault = false,
                        animatorController = fx,
                    },
                };
        }

        private static VRCAvatarDescriptor.CustomAnimLayer DefaultLayer(
            VRCAvatarDescriptor.AnimLayerType type
        )
        {
            return new VRCAvatarDescriptor.CustomAnimLayer
            {
                type = type,
                isDefault = true,
            };
        }

        private static AnimatorController CreateController(string name)
        {
            AnimatorController controller = new AnimatorController
            {
                name = name,
            };
            controller.layers = Array.Empty<AnimatorControllerLayer>();
            AssetDatabase.CreateAsset(
                controller,
                VerificationAssetFolder + "/" + name + ".controller"
            );
            return controller;
        }

        private static void AddSyntheticLumeMesh(GameObject avatar)
        {
            Mesh sourceMesh = CreateLumeMesh("APC_Lume_Source");
            Mesh targetMesh = CreateLumeMesh("APC_Lume_Target");

            var sourceObject = new GameObject("Body");
            sourceObject.transform.SetParent(avatar.transform, false);
            var sourceRenderer = sourceObject.AddComponent<SkinnedMeshRenderer>();
            sourceRenderer.sharedMesh = sourceMesh;

            var eyeObject = new GameObject("LumeOpticTest");
            eyeObject.transform.SetParent(avatar.transform, false);
            var renderer = eyeObject.AddComponent<SkinnedMeshRenderer>();
            renderer.sharedMesh = targetMesh;
            var sync = eyeObject.AddComponent<ModularAvatarBlendshapeSync>();
            foreach (string shape in LumeShapes())
            {
                var reference = new AvatarObjectReference();
                reference.Set(sourceObject);
                sync.Bindings.Add(new BlendshapeBinding
                {
                    ReferenceMesh = reference,
                    Blendshape = shape,
                    LocalBlendshape = shape,
                });
            }
        }

        private static Mesh CreateLumeMesh(string name)
        {
            var mesh = new Mesh { name = name };
            mesh.vertices = new[]
            {
                new Vector3(-0.1f, 0f, 0f),
                new Vector3(0.1f, 0f, 0f),
                new Vector3(0f, 0.1f, 0f),
            };
            mesh.triangles = new[] { 0, 1, 2 };
            var delta = new[]
            {
                Vector3.up * 0.01f,
                Vector3.up * 0.01f,
                Vector3.up * 0.01f,
            };
            foreach (string shape in LumeShapes())
            {
                mesh.AddBlendShapeFrame(shape, 100f, delta, null, null);
            }
            return mesh;
        }

        private static string[] LumeShapes() => new[]
        {
            "eye_look_up",
            "eye_look_down",
            "eye_look_left",
            "eye_look_right",
        };

        private static bool HasPositiveShapeCurve(
            Motion motion,
            string shapeName)
        {
            var clip = motion as AnimationClip;
            if (clip == null)
            {
                return false;
            }
            return AnimationUtility
                .GetCurveBindings(clip)
                .Where(binding =>
                    binding.propertyName == "blendShape." + shapeName)
                .Any(binding =>
                {
                    AnimationCurve curve =
                        AnimationUtility.GetEditorCurve(clip, binding);
                    return curve != null &&
                        curve.length > 0 &&
                        curve[curve.length - 1].value > 0f;
                });
        }

        private static void Assert(bool condition, string message)
        {
            if (!condition)
            {
                throw new InvalidOperationException(message);
            }
        }
    }
}
#endif
