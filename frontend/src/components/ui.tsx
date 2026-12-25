"use client";

import { Eye, Flame, Snowflake, Sun, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactElement, type ReactNode, cloneElement } from "react";
import { cn, words } from "@/lib/format";
import type { Temperature } from "@/lib/types";

const BUTTON = {
  primary: "bg-ink text-white hover:bg-ink-2",
  secondary: "border border-line-strong bg-surface text-fg hover:bg-hover",
  ghost: "text-soft hover:bg-hover hover:text-fg",
  danger: "border border-bad/35 bg-surface text-bad hover:bg-bad/8",
};
export type ButtonVariant = keyof typeof BUTTON;
export const buttonClass = (variant: ButtonVariant, className?: string) =>
  cn("inline-flex min-h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1 text-[13px] font-medium transition-colors disabled:opacity-45", BUTTON[variant], className);

export function Button({ variant = "secondary", busy, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} aria-busy={busy || undefined} className={buttonClass(variant, className)}>
      {busy && <Spinner />}{children}
    </button>
  );
}

export const ButtonLink = ({ href, variant = "primary", className, children }: { href: string; variant?: ButtonVariant; className?: string; children: ReactNode }) => (
  <Link href={href} className={buttonClass(variant, className)}>{children}</Link>
);

export const Spinner = ({ className }: { className?: string }) => (
  <span aria-hidden className={cn("inline-block size-3.5 shrink-0 rounded-full border-2 border-current border-t-transparent animate-[spin-slow_.8s_linear_infinite]", className)} />
);

export function Field({ label, hint, error, optional, children }: { label: string; hint?: string; error?: string; optional?: boolean; children: ReactElement<Record<string, unknown>> }) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1.5 flex items-baseline justify-between gap-2 text-[13px] font-medium">
        {label}{optional && <span className="text-[12px] font-normal text-mute">Optional</span>}
      </label>
      {cloneElement(children, { id, "aria-invalid": error ? true : undefined, "aria-describedby": error || hint ? `${id}-d` : undefined, className: cn("control", children.props.className as string) })}
      {(error || hint) && <p id={`${id}-d`} className={cn("mt-1.5 text-[12.5px]", error ? "text-bad" : "text-mute")}>{error ?? hint}</p>}
    </div>
  );
}

export function Panel({ title, action, children, className, bodyClass }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cn("min-w-0 rounded-lg border border-line bg-surface shadow-card", className)}>
      {title && <header className="flex min-h-11 items-center justify-between gap-3 border-b border-line px-4 py-1.5"><h2 className="heading text-[14px]">{title}</h2>{action}</header>}
      <div className={cn("p-4", bodyClass)}>{children}</div>
    </section>
  );
}

const TONE = { ok: "bg-ok", warn: "bg-warm", bad: "bg-bad", accent: "bg-accent", mute: "bg-mute/60" };
export type Tone = keyof typeof TONE;

/** A status always has a shape and words, never colour alone. */
export function Tag({ tone = "mute", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap text-[13px] text-soft", className)}>
      <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", TONE[tone])} />{children}
    </span>
  );
}

export const TEMPERATURE: Record<Temperature, { label: string; Icon: LucideIcon; badge: string; fill: string }> = {
  HOT: { label: "Hot", Icon: Flame, badge: "bg-[#fbe5dc] text-[#96300f]", fill: "bg-hot" },
  WARM: { label: "Warm", Icon: Sun, badge: "bg-[#faefd2] text-[#734a00]", fill: "bg-warm" },
  COLD: { label: "Cold", Icon: Snowflake, badge: "bg-[#dfecf6] text-[#1c5480]", fill: "bg-cold" },
  NEEDS_REVIEW: { label: "Needs review", Icon: Eye, badge: "bg-[#f6e3ee] text-[#7c2a5b]", fill: "bg-review" },
};
export function TemperatureBadge({ value, large }: { value: Temperature | null; large?: boolean }) {
  if (!value) return <span className="text-[13px] text-mute">Not analysed</span>;
  const { label, Icon, badge } = TEMPERATURE[value];
  return <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-[6px] font-medium", large ? "px-2 py-0.5 text-[13px]" : "px-1.5 text-[12px] leading-5", badge)}><Icon aria-hidden size={large ? 13 : 11} strokeWidth={2.3} />{label}</span>;
}

const CALL_TONE: Record<string, Tone> = { completed: "ok", failed: "bad", unknown: "bad", no_answer: "warn", busy: "warn", cancelled: "mute", queued: "accent", initiating: "accent", accepted: "accent" };
const CALL_LABEL: Record<string, string> = { accepted: "Waiting for result", unknown: "Outcome unknown", initiating: "Sending to provider" };
export const CallTag = ({ status }: { status: string }) => <Tag tone={CALL_TONE[status] ?? "mute"}>{CALL_LABEL[status] ?? words(status)}</Tag>;

const FACES = ["bg-[#f3e9d9] text-[#6b4f24]", "bg-[#f8e0d3] text-[#8a3a1a]", "bg-[#dbe8ec] text-[#28535f]", "bg-[#e3e9e0] text-[#41563b]", "bg-[#e9e9ec] text-[#4a4d56]"];
export function Avatar({ name, className }: { name: string; className?: string }) {
  const initials = name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const pick = [...name].reduce((n, c) => n + c.charCodeAt(0), 0) % FACES.length;
  return <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full text-[11px] font-medium", FACES[pick], className)}>{initials}</span>;
}

export function Empty({ title, children, action, icon: Icon }: { title: string; children?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      {Icon && <Icon size={20} strokeWidth={1.6} className="mb-3 text-mute" aria-hidden />}
      <p className="heading text-[14px]">{title}</p>
      {children && <p className="mt-1 max-w-xs text-[13.5px] text-mute">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorNote({ error, retry, className }: { error: unknown; retry?: () => void; className?: string }) {
  if (!error) return null;
  return (
    <div role="alert" className={cn("flex items-center justify-between gap-3 rounded-md border border-bad/30 bg-[#fdeeea] px-3.5 py-2.5 text-[13.5px] text-[#8c1f0f]", className)}>
      <span>{error instanceof Error ? error.message : String(error)}</span>
      {retry && <Button variant="ghost" onClick={retry}>Try again</Button>}
    </div>
  );
}

export const Skeleton = ({ rows = 4 }: { rows?: number }) => (
  <div aria-label="Loading" role="status" className="space-y-3 p-5">
    {Array.from({ length: rows }, (_, i) => <div key={i} className="h-4 animate-pulse rounded-full bg-hover" style={{ width: `${88 - (i % 3) * 17}%` }} />)}
  </div>
);

export function Sheet({ open, onClose, title, tools, children }: { open: boolean; onClose: () => void; title: string; tools?: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (open && !el?.open) el?.showModal();
    if (!open && el?.open) el.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title} onClick={(e) => e.target === ref.current && onClose()}
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-xl bg-surface text-fg shadow-pop backdrop:bg-ink/25 open:animate-[slide-in_.2s_cubic-bezier(.2,.8,.2,1)]">
      {open && (
        <div className="flex h-full flex-col">
          <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
            <h2 className="heading truncate text-[15px]">{title}</h2>
            <div className="flex shrink-0 items-center gap-1">{tools}<Button variant="ghost" onClick={onClose} aria-label="Close" className="px-2"><X size={18} /></Button></div>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto p-6">{children}</div>
        </div>
      )}
    </dialog>
  );
}

export function Tabs<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex w-fit max-w-full gap-0.5 overflow-x-auto rounded-md bg-hover p-0.5">
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)}
          className={cn("whitespace-nowrap rounded-[6px] px-2.5 py-1 text-[13px] font-medium text-mute transition-colors hover:text-fg", value === key && "bg-surface text-fg shadow-[0_1px_2px_rgb(23_24_28/0.12)]")}>{text}</button>
      ))}
    </div>
  );
}

export function Page({ title, intro, action, children }: { title: string; intro?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <>
      <header className="flex min-h-13 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-2 sm:px-6">
        <div className="flex flex-wrap items-baseline gap-x-3"><h1 className="heading text-[15px]">{title}</h1>{intro && <p className="text-[13px] text-mute">{intro}</p>}</div>
        {action}
      </header>
      <div className="mx-auto w-full max-w-[1360px] px-4 py-5 sm:px-6">{children}</div>
    </>
  );
}

export const Facts = ({ items }: { items: [string, ReactNode][] }) => (
  <dl className="grid grid-cols-[minmax(92px,auto)_1fr] gap-x-4 gap-y-2.5">
    {items.map(([k, v]) => <div key={k} className="contents"><dt className="text-mute">{k}</dt><dd className="min-w-0 break-words">{v || <span className="text-mute">Not given</span>}</dd></div>)}
  </dl>
);
