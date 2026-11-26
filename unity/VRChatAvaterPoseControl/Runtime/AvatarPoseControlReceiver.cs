using UnityEngine;
using VRC.SDKBase;

namespace APC
{
    public static class APCGazeCapabilities
    {
        public const int EyeBones = 1 << 0;
        public const int FaceEmo = 1 << 1;
        public const int FaceEmoEyeAnimation = 1 << 2;
        public const int FaceTracking = 1 << 3;
        public const int EyeLookShapes = 1 << 4;
        public const int EyeLookForwarding = 1 << 5;
        public const int ForceLayer = 1 << 6;
        public const int MmdLayerControl = 1 << 7;
        public const int LumeOptic = 1 << 8;
    }

    /// <summary>
    /// Editor-only installation marker. NDMF expands this marker into Modular
    /// Avatar parameters, animator merge components, and menu assets at build
    /// time, then removes it from the generated avatar.
    /// </summary>
    [AddComponentMenu("APC/Avatar Pose Control Receiver (MA + NDMF)")]
    [DisallowMultipleComponent]
    public sealed class AvatarPoseControlReceiver : MonoBehaviour, IEditorOnly
    {
        [Header("1. Parameter synchronization")]
        [Tooltip("Enable TDM parameter synchronization so remote users can see the streamed pose.")]
        public bool enableParameterSync = true;

        [Tooltip("Number of parallel TDM buses. Two buses use approximately 43 sync bits.")]
        [Range(1, 4)]
        public int tdmBusCount = 2;

        [Header("2. Muscle range")]
        [Tooltip("Include the 40 Humanoid finger muscle channels.")]
        public bool includeFingerMuscles = true;

        [Tooltip("Maximum range of the in-game menu height radial puppet, in meters.")]
        [Range(0.5f, 3.0f)]
        public float maxMenuHeightOffset = 1.5f;

        [Header("3. Expression menu and FaceEmo")]
        [Tooltip("Install the APC submenu through Modular Avatar Menu Installer.")]
        public bool installExpressionMenu = true;

        [Tooltip("Keep the Enable parameter across world changes. Usually disabled.")]
        public bool saveEnableParameter = false;

        [Header("4. Eye gaze compatibility")]
        [Tooltip("Expose local-only eye-gaze capability metadata and generate optional compatibility routes.")]
        public bool enableGazeCompatibility = true;

        [Tooltip(
            "Experimental: generate the optional weight-zero FX gaze override. " +
            "Disabled by default because VRC_AnimatorLayerControl creation differs across VRC SDK versions."
        )]
        public bool alwaysGenerateGazeOverrideLayer = false;

        [Tooltip("Allow the optional expression override layer to remain disabled in MMD worlds. Keep enabled to preserve MMD expression takeover.")]
        public bool disableGazeOverrideInMmdWorlds = true;

        [Tooltip("Invert the optional animator fallback's horizontal eye direction if the avatar rig uses the opposite convention.")]
        public bool invertGazeHorizontal = false;

        [Tooltip("Invert the optional animator fallback's vertical eye direction if the avatar rig uses the opposite convention.")]
        public bool invertGazeVertical = false;

        [Tooltip("Optional Lume Optic/Triturbo mesh whose directional blendshapes should be driven by the gaze override.")]
        public SkinnedMeshRenderer gazeEyeShapeMesh;

        [Tooltip("Upward gaze blendshape name. Auto-detected when the mesh is left empty.")]
        public string gazeShapeUp = "eye_look_up";

        [Tooltip("Downward gaze blendshape name. Auto-detected when the mesh is left empty.")]
        public string gazeShapeDown = "eye_look_down";

        [Tooltip("Leftward gaze blendshape name. Auto-detected when the mesh is left empty.")]
        public string gazeShapeLeft = "eye_look_left";

        [Tooltip("Rightward gaze blendshape name. Auto-detected when the mesh is left empty.")]
        public string gazeShapeRight = "eye_look_right";

        public int GetEstimatedSyncedBits()
        {
            if (!enableParameterSync)
            {
                return 0;
            }

            return 11 + (Mathf.Clamp(tdmBusCount, 1, 4) * 16);
        }
    }
}
