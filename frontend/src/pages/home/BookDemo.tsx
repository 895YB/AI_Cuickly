import { CheckCircle2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button, Select, TextInput } from "../../components/ui.tsx";
import { ApiError } from "../../lib/api.ts";

const SPEND_BANDS = [
  ["", "Choose a range"],
  ["under_10k", "Under $10,000"],
  ["10k_50k", "$10,000 – $50,000"],
  ["50k_250k", "$50,000 – $250,000"],
  ["250k_plus", "Over $250,000"],
  ["not_sure", "Not sure"],
] as const;

type Fields = {
  name: string;
  email: string;
  company: string;
  role: string;
  monthly_ai_spend: string;
  website: string;
};
type Errors = Partial<Record<keyof Fields, string>>;
const EMPTY: Fields = {
  name: "",
  email: "",
  company: "",
  role: "",
  monthly_ai_spend: "",
  website: "",
};
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validate(f: Fields): Errors {
  const e: Errors = {};
  if (!f.name.trim()) e.name = "Enter your name.";
  if (!EMAIL.test(f.email.trim())) e.email = "Enter a work email address, like you@company.com.";
  if (!f.company.trim()) e.company = "Enter your company's name.";
  if (!f.role.trim()) e.role = "Enter your role.";
  if (!f.monthly_ai_spend) e.monthly_ai_spend = 'Choose a range, or "Not sure".';
  return e;
}

/** "Book a demo": inline validation, a real POST, and a success state. */
export function BookDemo() {
  const [fields, setFields] = useState<Fields>(EMPTY);
  const [touched, setTouched] = useState<Partial<Record<keyof Fields, boolean>>>({});
  const [status, setStatus] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState<string | null>(null);
  const errors = validate(fields);
  const show = (k: keyof Fields) => (touched[k] ? errors[k] : undefined);
  const bind = (k: keyof Fields) => ({
    name: k,
    value: fields[k],
    onChange: (e: { target: { value: string } }) =>
      setFields((f) => ({ ...f, [k]: e.target.value })),
    onBlur: () => setTouched((t) => ({ ...t, [k]: true })),
    error: show(k),
  });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setTouched({ name: true, email: true, company: true, role: true, monthly_ai_spend: true });
    if (Object.keys(errors).length) return;
    setStatus("sending");
    setError(null);
    try {
      const response = await fetch("/api/v1/demo-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(fields),
      });
      if (!response.ok)
        throw new ApiError(response.status, await response.json().catch(() => null));
      setStatus("sent");
    } catch (e) {
      setStatus("idle");
      setError(
        e instanceof ApiError && e.status === 429
          ? "Too many requests from this network. Please try again in an hour."
          : "We couldn't send your request. Please try again in a moment.",
      );
    }
  };

  if (status === "sent") {
    return (
      <div role="status" className="flex flex-col items-start gap-3 border border-line p-6">
        <CheckCircle2 aria-hidden="true" className="size-6 text-good" />
        <p className="display text-3xl">Thanks, {fields.name.trim().split(" ")[0]}.</p>
        <p className="text-[0.9375rem] text-muted">
          We'll reply to {fields.email.trim()} to find a time.
        </p>
      </div>
    );
  }

  return (
    <form onSubmit={submit} noValidate className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <TextInput label="Name" autoComplete="name" {...bind("name")} />
      <TextInput label="Work email" type="email" autoComplete="email" {...bind("email")} />
      <TextInput label="Company" autoComplete="organization" {...bind("company")} />
      <TextInput
        label="Role"
        autoComplete="organization-title"
        placeholder="e.g. VP Engineering"
        {...bind("role")}
      />
      <div className="sm:col-span-2">
        <Select label="Monthly AI spend (USD)" {...bind("monthly_ai_spend")}>
          {SPEND_BANDS.map(([v, l]) => (
            <option key={v} value={v} disabled={!v}>
              {l}
            </option>
          ))}
        </Select>
      </div>
      {/* Honeypot for bots: hidden from people and from assistive technology. */}
      <div aria-hidden="true" className="absolute -left-[9999px] h-0 w-0 overflow-hidden">
        <label>
          Website
          <input
            tabIndex={-1}
            autoComplete="off"
            name="website"
            value={fields.website}
            onChange={(e) => setFields((f) => ({ ...f, website: e.target.value }))}
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="text-sm text-critical sm:col-span-2">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4 sm:col-span-2">
        <Button type="submit" variant="primary" disabled={status === "sending"}>
          {status === "sending" ? "Sending…" : "Book a demo"}
        </Button>
        <p className="text-xs text-muted">We use these details only to arrange the demo.</p>
      </div>
    </form>
  );
}
