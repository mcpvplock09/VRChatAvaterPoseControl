#if UNITY_EDITOR
using System;
using System.Linq;
using nadena.dev.modular_avatar.core;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using VRC.SDK3.Avatars.Components;
using VRC.SDK3.Avatars.ScriptableObjects;

namespace Minito.OSCPose.Tests
{
    public static class MinitoPackageVerification
    {
        private const string VerificationAssetFolder =
            "Assets/Minito_OSCPOSE_Verification";
        private const string PrefabPath =
            "Assets/Minito_OSCPOSE/Runtime/Prefabs/Minito_OSCPOSE.prefab";

        public static void Run()
        {
            GameObject avatar = null;
            try
            {
                GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(
                    PrefabPath
                );
                Assert(prefab != null, "Minito_OSCPOSE.prefab is missing");
                Assert(
                    prefab.GetComponent<MinitoOSCPoseReceiver>() != null,
                    "prefab does not contain MinitoOSCPoseReceiver"
                );

                AssetDatabase.DeleteAsset(VerificationAssetFolder);
                AssetDatabase.CreateFolder("Assets", "Minito_OSCPOSE_Verification");

                avatar = new GameObject("SyntheticMinitoAvatar");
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
                instance.name = "Minito_OSCPOSE";
                Assert(
                    PrefabUtility.IsPartOfPrefabInstance(instance),
                    "installed Minito object is not a linked prefab instance"
                );
                Assert(
                    PrefabUtility.GetCorrespondingObjectFromSource(instance)
                    == prefab,
                    "installed Minito object points to the wrong prefab"
                );
                PrefabUtility.UnpackPrefabInstance(
                    instance,
                    PrefabUnpackMode.Completely,
                    InteractionMode.AutomatedAction
                );

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                Assert(
                    avatar.GetComponentInChildren<MinitoOSCPoseReceiver>(true)
                    == null,
                    "NDMF did not remove the Minito marker component"
                );
                VRCAvatarDescriptor processed =
                    avatar.GetComponent<VRCAvatarDescriptor>();
                VRCExpressionParameters processedParameters =
                    processed.expressionParameters;
                Assert(
                    processedParameters != null &&
                    processedParameters.parameters.Any(parameter =>
                        parameter.name == "Minito/OSC/Enable"
                    ),
                    "Modular Avatar did not install Minito/OSC/Enable"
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
                        layer.name.StartsWith("Minito_OSC_TDM_Bus")
                    ),
                    "Modular Avatar did not merge the Minito FX layers"
                );
                Assert(
                    processedAction != null &&
                    processedAction.layers.Any(layer =>
                        layer.name == "Minito_OSC_BaseRootPose"
                    ),
                    "Modular Avatar did not merge the Minito Action layers"
                );
                Assert(
                    processed.expressionsMenu != null &&
                    processed.expressionsMenu.controls.Any(control =>
                        control.name == "Minito OSC Pose"
                    ),
                    "Modular Avatar did not install the Minito menu"
                );

                Debug.Log("MINITO_UNITYPACKAGE_VERIFICATION_OK");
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
