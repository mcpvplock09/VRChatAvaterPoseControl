using UnityEngine;
using VRC.SDKBase;

namespace Minito.OSCPose
{
    /// <summary>
    /// Editor-only installation marker. NDMF expands this marker into Modular
    /// Avatar parameters, animator merge components, and menu assets at build
    /// time, then removes it from the generated avatar.
    /// </summary>
    [AddComponentMenu("Minito OSCPOSE/Minito OSC Pose Receiver (MA + NDMF)")]
    [DisallowMultipleComponent]
    public sealed class MinitoOSCPoseReceiver : MonoBehaviour, IEditorOnly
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
        [Tooltip("Install the Minito OSC Pose submenu through Modular Avatar Menu Installer.")]
        public bool installExpressionMenu = true;

        [Tooltip("Keep the Enable parameter across world changes. Usually disabled.")]
        public bool saveEnableParameter = false;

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
