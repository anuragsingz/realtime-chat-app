import { useEffect, useRef } from "react";
import { Mic, MicOff, Phone, PhoneOff, Video, VideoOff } from "lucide-react";
import type { ActiveCallInfo } from "../hooks/useWebRTCCall";
import { Avatar } from "./Avatar";

interface Props {
  call: ActiveCallInfo | null;
  localStream: MediaStream | null;
  remoteStream: MediaStream | null;
  onAccept: () => void;
  onReject: () => void;
  onEnd: () => void;
  onToggleMute: () => void;
  onToggleCamera: () => void;
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function CallModal({
  call,
  localStream,
  remoteStream,
  onAccept,
  onReject,
  onEnd,
  onToggleMute,
  onToggleCamera,
}: Props) {
  const localVideoRef = useRef<HTMLVideoElement | null>(null);
  const remoteVideoRef = useRef<HTMLVideoElement | null>(null);
  const remoteAudioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (localVideoRef.current && localStream) {
      localVideoRef.current.srcObject = localStream;
    }
  }, [localStream, call?.phase]);

  useEffect(() => {
    if (remoteVideoRef.current && remoteStream) {
      remoteVideoRef.current.srcObject = remoteStream;
    }
    if (remoteAudioRef.current && remoteStream) {
      remoteAudioRef.current.srcObject = remoteStream;
    }
  }, [remoteStream, call?.phase]);

  if (!call) return null;

  const isVideo = call.callType === "video";
  const statusLabel =
    call.phase === "incoming"
      ? `Incoming ${isVideo ? "video" : "voice"} call…`
      : call.phase === "calling"
      ? `Calling (${isVideo ? "video" : "voice"})…`
      : call.phase === "connecting"
      ? "Connecting…"
      : formatDuration(call.durationSec);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/90 p-4 backdrop-blur-md">
      <div className="relative flex w-full max-w-2xl flex-col items-center justify-between overflow-hidden rounded-3xl border border-slate-800 bg-slate-900 p-6 text-white shadow-2xl">
        {/* Always play remote audio */}
        <audio ref={remoteAudioRef} autoPlay playsInline />

        {/* Video stage */}
        {isVideo && call.phase === "connected" ? (
          <div className="relative mb-6 h-[56vh] w-full overflow-hidden rounded-2xl bg-slate-950">
            <video
              ref={remoteVideoRef}
              autoPlay
              muted
              playsInline
              className="h-full w-full object-cover"
            />
            <div className="absolute left-3 top-3 rounded-full bg-slate-950/70 px-3 py-1 text-xs font-semibold backdrop-blur">
              {call.peerName} • {statusLabel}
            </div>
            <video
              ref={localVideoRef}
              autoPlay
              muted
              playsInline
              className={`absolute bottom-3 right-3 h-32 w-24 rounded-xl border-2 border-white/30 bg-slate-800 object-cover shadow-lg sm:h-40 sm:w-32 ${
                call.cameraOff ? "opacity-30" : ""
              }`}
              style={{ transform: "scaleX(-1)" }}
            />
          </div>
        ) : (
          <div className="flex flex-col items-center py-12 text-center">
            <div
              className={`rounded-full p-2 ${
                call.phase === "incoming" || call.phase === "calling"
                  ? "animate-pulse ring-4 ring-brand-500/40"
                  : ""
              }`}
            >
              <Avatar name={call.peerName} src={call.peerAvatar} size="lg" />
            </div>
            <h2 className="mt-5 text-2xl font-bold">{call.peerName}</h2>
            <p className="mt-1.5 text-sm font-medium text-indigo-300">{statusLabel}</p>
            {isVideo && call.phase === "calling" && localStream && (
              <video
                ref={localVideoRef}
                autoPlay
                muted
                playsInline
                className="mt-5 h-36 w-28 rounded-xl border border-slate-700 object-cover"
                style={{ transform: "scaleX(-1)" }}
              />
            )}
          </div>
        )}

        {/* Controls */}
        <div className="flex items-center gap-4">
          {call.phase === "incoming" ? (
            <>
              <button
                onClick={onReject}
                className="flex h-14 w-14 items-center justify-center rounded-full bg-rose-600 text-white shadow-lg transition hover:bg-rose-700"
                title="Decline call"
                aria-label="Decline call"
              >
                <PhoneOff className="h-6 w-6" />
              </button>
              <button
                onClick={onAccept}
                className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-600 text-white shadow-lg transition hover:bg-emerald-700"
                title="Accept call"
                aria-label="Accept call"
              >
                {isVideo ? <Video className="h-6 w-6" /> : <Phone className="h-6 w-6" />}
              </button>
            </>
          ) : (
            <>
              <button
                onClick={onToggleMute}
                className={`flex h-12 w-12 items-center justify-center rounded-full transition ${
                  call.muted
                    ? "bg-amber-500 text-slate-950"
                    : "bg-slate-800 text-white hover:bg-slate-700"
                }`}
                title={call.muted ? "Unmute" : "Mute"}
                aria-label={call.muted ? "Unmute microphone" : "Mute microphone"}
              >
                {call.muted ? <MicOff className="h-5 w-5" /> : <Mic className="h-5 w-5" />}
              </button>

              {isVideo && (
                <button
                  onClick={onToggleCamera}
                  className={`flex h-12 w-12 items-center justify-center rounded-full transition ${
                    call.cameraOff
                      ? "bg-amber-500 text-slate-950"
                      : "bg-slate-800 text-white hover:bg-slate-700"
                  }`}
                  title={call.cameraOff ? "Turn camera on" : "Turn camera off"}
                  aria-label={call.cameraOff ? "Turn camera on" : "Turn camera off"}
                >
                  {call.cameraOff ? <VideoOff className="h-5 w-5" /> : <Video className="h-5 w-5" />}
                </button>
              )}

              <button
                onClick={onEnd}
                className="flex h-14 w-14 items-center justify-center rounded-full bg-rose-600 text-white shadow-lg transition hover:bg-rose-700"
                title="End call"
                aria-label="End call"
              >
                <PhoneOff className="h-6 w-6" />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
