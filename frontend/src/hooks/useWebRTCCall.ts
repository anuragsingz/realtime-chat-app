import { useCallback, useEffect, useRef, useState } from "react";
import type { UserSummary, WsEnvelope } from "../types/chat";

export type CallType = "audio" | "video";
export type CallPhase = "idle" | "calling" | "incoming" | "connecting" | "connected";

export interface ActiveCallInfo {
  phase: CallPhase;
  callType: CallType;
  conversationId: number;
  peerId: number;
  peerName: string;
  peerAvatar?: string | null;
  muted: boolean;
  cameraOff: boolean;
  durationSec: number;
}

const RTC_CONFIG: RTCConfiguration = {
  iceServers: [
    { urls: "stun:stun.l.google.com:19302" },
    { urls: "stun:stun1.l.google.com:19302" },
  ],
};

interface Options {
  sendWs: (event: string, data: Record<string, unknown>) => boolean;
  onError: (msg: string) => void;
  onInfo?: (msg: string) => void;
}

export function useWebRTCCall({ sendWs, onError, onInfo }: Options) {
  const [call, setCall] = useState<ActiveCallInfo | null>(null);
  const [localStream, setLocalStream] = useState<MediaStream | null>(null);
  const [remoteStream, setRemoteStream] = useState<MediaStream | null>(null);

  const pcRef = useRef<RTCPeerConnection | null>(null);
  const localStreamRef = useRef<MediaStream | null>(null);
  const pendingOfferRef = useRef<RTCSessionDescriptionInit | null>(null);
  const pendingIceRef = useRef<RTCIceCandidateInit[]>([]);
  const callRef = useRef<ActiveCallInfo | null>(null);
  const sendWsRef = useRef(sendWs);
  const onErrorRef = useRef(onError);
  const onInfoRef = useRef(onInfo);

  callRef.current = call;
  sendWsRef.current = sendWs;
  onErrorRef.current = onError;
  onInfoRef.current = onInfo;

  // Duration ticker while connected
  useEffect(() => {
    if (call?.phase !== "connected") return;
    const timer = window.setInterval(() => {
      setCall((prev) => (prev ? { ...prev, durationSec: prev.durationSec + 1 } : null));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [call?.phase]);

  const cleanup = useCallback(() => {
    if (pcRef.current) {
      pcRef.current.onicecandidate = null;
      pcRef.current.ontrack = null;
      pcRef.current.onconnectionstatechange = null;
      pcRef.current.close();
      pcRef.current = null;
    }
    if (localStreamRef.current) {
      localStreamRef.current.getTracks().forEach((t) => t.stop());
      localStreamRef.current = null;
    }
    pendingOfferRef.current = null;
    pendingIceRef.current = [];
    setLocalStream(null);
    setRemoteStream(null);
    setCall(null);
  }, []);

  const createPeerConnection = useCallback(
    (conversationId: number, peerId: number) => {
      const pc = new RTCPeerConnection(RTC_CONFIG);

      pc.onicecandidate = (evt) => {
        if (evt.candidate) {
          sendWsRef.current("call.ice", {
            conversation_id: conversationId,
            to_user_id: peerId,
            candidate: evt.candidate.toJSON(),
          });
        }
      };

      const incoming = new MediaStream();
      pc.ontrack = (evt) => {
        if (evt.streams && evt.streams[0]) {
          setRemoteStream(evt.streams[0]);
        } else {
          incoming.addTrack(evt.track);
          setRemoteStream(new MediaStream(incoming.getTracks()));
        }
      };

      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") {
          setCall((prev) => (prev ? { ...prev, phase: "connected" } : null));
        } else if (pc.connectionState === "failed") {
          onErrorRef.current("Call connection lost.");
          cleanup();
        }
      };

      pcRef.current = pc;
      return pc;
    },
    [cleanup]
  );

  const flushIceQueue = useCallback(async (pc: RTCPeerConnection) => {
    const queue = pendingIceRef.current;
    pendingIceRef.current = [];
    for (const candidate of queue) {
      try {
        await pc.addIceCandidate(new RTCIceCandidate(candidate));
      } catch {
        // Ignore stale ICE candidates
      }
    }
  }, []);

  const acquireMedia = useCallback(async (callType: CallType) => {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Your browser does not support camera/microphone access over this connection.");
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: true,
      video: callType === "video",
    });
    localStreamRef.current = stream;
    setLocalStream(stream);
    return stream;
  }, []);

  const startCall = useCallback(
    async (conversationId: number, peer: UserSummary, callType: CallType) => {
      if (callRef.current) {
        onErrorRef.current("You are already in a call.");
        return;
      }
      setCall({
        phase: "calling",
        callType,
        conversationId,
        peerId: peer.id,
        peerName: peer.display_name,
        peerAvatar: peer.avatar_url,
        muted: false,
        cameraOff: false,
        durationSec: 0,
      });

      try {
        const stream = await acquireMedia(callType);
        const pc = createPeerConnection(conversationId, peer.id);
        stream.getTracks().forEach((track) => pc.addTrack(track, stream));

        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);

        const sent = sendWsRef.current("call.offer", {
          conversation_id: conversationId,
          to_user_id: peer.id,
          call_type: callType,
          sdp: offer,
        });
        if (!sent) {
          throw new Error("WebSocket disconnected. Please wait until reconnected.");
        }
      } catch (err) {
        onErrorRef.current(err instanceof Error ? err.message : "Could not start call.");
        cleanup();
      }
    },
    [acquireMedia, createPeerConnection, cleanup]
  );

  const acceptCall = useCallback(async () => {
    const info = callRef.current;
    const offer = pendingOfferRef.current;
    if (!info || info.phase !== "incoming" || !offer) return;

    setCall((prev) => (prev ? { ...prev, phase: "connecting" } : null));
    try {
      const stream = await acquireMedia(info.callType);
      const pc = createPeerConnection(info.conversationId, info.peerId);
      stream.getTracks().forEach((track) => pc.addTrack(track, stream));

      await pc.setRemoteDescription(new RTCSessionDescription(offer));
      await flushIceQueue(pc);

      const answer = await pc.createAnswer();
      await pc.setLocalDescription(answer);

      sendWsRef.current("call.answer", {
        conversation_id: info.conversationId,
        to_user_id: info.peerId,
        sdp: answer,
      });
      setCall((prev) => (prev ? { ...prev, phase: "connected" } : null));
    } catch (err) {
      onErrorRef.current(err instanceof Error ? err.message : "Could not accept call.");
      sendWsRef.current("call.reject", {
        conversation_id: info.conversationId,
        to_user_id: info.peerId,
        reason: "error",
      });
      cleanup();
    }
  }, [acquireMedia, createPeerConnection, flushIceQueue, cleanup]);

  const rejectCall = useCallback(() => {
    const info = callRef.current;
    if (info) {
      sendWsRef.current("call.reject", {
        conversation_id: info.conversationId,
        to_user_id: info.peerId,
        reason: "declined",
      });
    }
    cleanup();
  }, [cleanup]);

  const endCall = useCallback(() => {
    const info = callRef.current;
    if (info) {
      sendWsRef.current("call.end", {
        conversation_id: info.conversationId,
        to_user_id: info.peerId,
      });
    }
    cleanup();
  }, [cleanup]);

  const toggleMute = useCallback(() => {
    const stream = localStreamRef.current;
    if (!stream) return;
    const nextMuted = !callRef.current?.muted;
    stream.getAudioTracks().forEach((t) => {
      t.enabled = !nextMuted;
    });
    setCall((prev) => (prev ? { ...prev, muted: nextMuted } : null));
  }, []);

  const toggleCamera = useCallback(() => {
    const stream = localStreamRef.current;
    if (!stream) return;
    const nextOff = !callRef.current?.cameraOff;
    stream.getVideoTracks().forEach((t) => {
      t.enabled = !nextOff;
    });
    setCall((prev) => (prev ? { ...prev, cameraOff: nextOff } : null));
  }, []);

  const handleCallSignal = useCallback(
    async (env: WsEnvelope) => {
      const { event, data } = env;
      const convId = Number(data.conversation_id);
      const fromId = Number(data.from_user_id);

      if (event === "call.offer") {
        if (callRef.current) {
          sendWsRef.current("call.reject", {
            conversation_id: convId,
            to_user_id: fromId,
            reason: "busy",
          });
          return;
        }
        pendingOfferRef.current = data.sdp as RTCSessionDescriptionInit;
        pendingIceRef.current = [];
        setCall({
          phase: "incoming",
          callType: (data.call_type === "video" ? "video" : "audio") as CallType,
          conversationId: convId,
          peerId: fromId,
          peerName: String(data.from_user_name || "User"),
          peerAvatar: (data.from_avatar_url as string | null) ?? null,
          muted: false,
          cameraOff: false,
          durationSec: 0,
        });
      } else if (event === "call.answer") {
        const pc = pcRef.current;
        if (pc && data.sdp) {
          try {
            await pc.setRemoteDescription(new RTCSessionDescription(data.sdp as RTCSessionDescriptionInit));
            await flushIceQueue(pc);
            setCall((prev) => (prev ? { ...prev, phase: "connected" } : null));
          } catch (err) {
            onErrorRef.current(err instanceof Error ? err.message : "Failed to complete call handshake.");
            cleanup();
          }
        }
      } else if (event === "call.ice") {
        const candidate = data.candidate as RTCIceCandidateInit | undefined;
        if (!candidate) return;
        const pc = pcRef.current;
        if (pc && pc.remoteDescription) {
          try {
            await pc.addIceCandidate(new RTCIceCandidate(candidate));
          } catch {
            // ignore
          }
        } else {
          pendingIceRef.current.push(candidate);
        }
      } else if (event === "call.reject") {
        const reason = String(data.reason || "declined");
        onInfoRef.current?.(reason === "busy" ? "User is currently busy on another call." : "Call declined.");
        cleanup();
      } else if (event === "call.end") {
        onInfoRef.current?.("Call ended.");
        cleanup();
      }
    },
    [flushIceQueue, cleanup]
  );

  // Ensure tracks stop on unmount
  useEffect(() => cleanup, [cleanup]);

  return {
    call,
    localStream,
    remoteStream,
    startCall,
    acceptCall,
    rejectCall,
    endCall,
    toggleMute,
    toggleCamera,
    handleCallSignal,
  };
}
