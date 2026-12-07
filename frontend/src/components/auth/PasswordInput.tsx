import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { inputCls } from "../ui";

interface PasswordInputProps {
  id: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  minLength?: number;
  required?: boolean;
  showStrength?: boolean;
  autoComplete?: string;
}

function strengthOf(pw: string): { score: number; label: string; color: string } {
  let s = 0;
  if (pw.length >= 8) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  if (s <= 1) return { score: 1, label: "Weak", color: "bg-bad" };
  if (s === 2) return { score: 2, label: "Fair", color: "bg-pager" };
  if (s === 3) return { score: 3, label: "Good", color: "bg-cyan" };
  return { score: 4, label: "Strong", color: "bg-ok" };
}

export default function PasswordInput({
  id,
  value,
  onChange,
  placeholder = "••••••••",
  minLength,
  required,
  showStrength = false,
  autoComplete,
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);
  const st = strengthOf(value);

  return (
    <div>
      <div className="relative">
        <input
          id={id}
          type={visible ? "text" : "password"}
          className={`${inputCls} w-full pr-10`}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          minLength={minLength}
          required={required}
          autoComplete={autoComplete}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? "Hide password" : "Show password"}
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-mute hover:text-ink"
        >
          {visible ? <EyeOff size={15} /> : <Eye size={15} />}
        </button>
      </div>
      {showStrength && value.length > 0 && (
        <div className="mt-1.5 flex items-center gap-2">
          <div className="grid flex-1 grid-cols-4 gap-1">
            {[1, 2, 3, 4].map((n) => (
              <span
                key={n}
                className={`h-1 rounded-full transition-colors ${n <= st.score ? st.color : "bg-navy-700"}`}
              />
            ))}
          </div>
          <span className="text-[11px] text-mute">{st.label}</span>
        </div>
      )}
    </div>
  );
}
