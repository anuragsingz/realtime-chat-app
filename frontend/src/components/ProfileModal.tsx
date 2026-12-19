import { useState } from "react";
import { Camera, Moon, Sun, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { getErrorMessage } from "../services/api";
import { chatApi } from "../services/chatApi";
import { Avatar } from "./Avatar";

export function ProfileModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user, setUser } = useAuth();
  const { isDark, toggle } = useTheme();
  const toast = useToast();

  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [bio, setBio] = useState(user?.bio || "");
  const [saving, setSaving] = useState(false);

  if (!open || !user) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await chatApi.updateProfile({
        display_name: displayName.trim() || user.display_name,
        bio: bio.trim() || null,
      });
      setUser(updated);
      toast.success("Profile updated!");
      onClose();
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleAvatar = async (file?: File) => {
    if (!file) return;
    try {
      const updated = await chatApi.uploadAvatar(file);
      setUser(updated);
      toast.success("Profile picture updated!");
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-slate-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold">Profile Settings</h2>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mb-5 flex items-center gap-4">
          <Avatar name={user.display_name} src={user.avatar_url} size="lg" online />
          <div>
            <p className="font-bold">{user.display_name}</p>
            <p className="text-xs text-slate-500">{user.email}</p>
            <label className="mt-1 inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-brand-500 hover:underline">
              <Camera className="h-3.5 w-3.5" /> Upload avatar
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                className="hidden"
                onChange={(e) => handleAvatar(e.target.files?.[0])}
              />
            </label>
          </div>
        </div>

        <form onSubmit={handleSave} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-500">Display Name</label>
            <input
              type="text"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-500">Bio / Status</label>
            <textarea
              rows={2}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              placeholder="Hey there! I'm using PulseChat."
              className="input-field"
            />
          </div>

          <button
            type="button"
            onClick={toggle}
            className="btn-secondary w-full justify-between"
          >
            <span className="text-xs font-semibold">Appearance</span>
            <span className="inline-flex items-center gap-1.5 text-xs">
              {isDark ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
              {isDark ? "Dark mode" : "Light mode"}
            </span>
          </button>

          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="btn-primary">
              {saving ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
