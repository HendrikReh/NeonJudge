import React, { useCallback, useEffect, useId, useRef, useState } from 'react';

/** Join class names, skipping empty parts. */
export const cx = (...parts: Array<string | false | null | undefined>): string => parts.filter(Boolean).join(' ');

// Shared Tailwind class strings (use with cx when an element needs extra classes).
export const CARD = 'bg-panel border border-line rounded-xl';
export const INSET = 'p-3 rounded-lg bg-inset border border-line';
export const FIELD =
  'w-full rounded-lg border border-line-strong bg-inset px-2.5 py-1.5 text-ink hover:border-muted disabled:opacity-50';

const BUTTON_BASE =
  'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition disabled:opacity-45 disabled:cursor-not-allowed';
const BUTTON_VARIANT = {
  primary: 'bg-accent hover:bg-accent-hover text-white border border-transparent',
  secondary: 'bg-raised hover:border-muted text-ink border border-line-strong',
  ghost: 'text-soft hover:bg-raised hover:text-ink border border-transparent',
  danger: 'bg-fail hover:bg-rose-600 text-white border border-transparent',
} as const;
const BUTTON_SIZE = { md: 'px-3 py-1.5', sm: 'px-2 py-1' } as const;

export type ButtonVariant = keyof typeof BUTTON_VARIANT;

/** Button look for elements that are not buttons (download links, file pickers). */
export const buttonClass = (variant: ButtonVariant = 'primary', size: keyof typeof BUTTON_SIZE = 'md') =>
  cx(BUTTON_BASE, BUTTON_VARIANT[variant], BUTTON_SIZE[size]);

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: keyof typeof BUTTON_SIZE }
> = ({ variant = 'primary', size = 'md', className, type = 'button', ...rest }) => (
  <button type={type} className={cx(BUTTON_BASE, BUTTON_VARIANT[variant], BUTTON_SIZE[size], className)} {...rest} />
);

/** Small ✕ button. `label` is what a screen reader announces and what the tooltip shows. */
export const RemoveButton: React.FC<{ label: string; onClick: (e: React.MouseEvent) => void }> = ({ label, onClick }) => (
  <button
    type="button"
    aria-label={label}
    title={label}
    onClick={onClick}
    className="shrink-0 w-6 h-6 rounded text-muted hover:text-fail-ink hover:bg-raised"
  >
    ✕
  </button>
);

/** Dark panel used for every page section. */
export const Card: React.FC<React.HTMLAttributes<HTMLElement> & { as?: 'div' | 'section' | 'article' }> = ({
  as: Tag = 'div',
  className,
  ...rest
}) => <Tag className={cx(CARD, className)} {...rest} />;

/** Page title with one line on what the page is for, and the page's actions on the right. */
export const PageHeader: React.FC<{ title: string; children: React.ReactNode; actions?: React.ReactNode }> = ({
  title,
  children,
  actions,
}) => (
  <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 pb-1">
    <div className="max-w-[75ch]">
      <h1 className="text-xl font-semibold text-balance">{title}</h1>
      <p className="mt-0.5 text-sm text-muted text-pretty">{children}</p>
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

/** Card with a heading, an optional explanation and optional controls on the right. */
export const Section: React.FC<{
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  /** Content runs to the card edge (tables, lists). */
  flush?: boolean;
  className?: string;
  children: React.ReactNode;
}> = ({ title, description, actions, flush, className, children }) => (
  <Card as="section" className={cx(flush && 'overflow-hidden', className)}>
    <div className={cx('px-4 pt-3.5 flex flex-wrap items-start justify-between gap-x-4 gap-y-2', flush ? 'pb-3 border-b border-line' : 'pb-3')}>
      <div className="min-w-0">
        <h2 className="text-sm font-semibold">{title}</h2>
        {description && <p className="mt-0.5 text-muted max-w-[80ch] text-pretty">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
    <div className={flush ? undefined : 'px-4 pb-4'}>{children}</div>
  </Card>
);

/** Form control with its label above and an optional hint below. */
export const Field: React.FC<{ label: React.ReactNode; hint?: React.ReactNode; className?: string; children: React.ReactNode }> = ({
  label,
  hint,
  className,
  children,
}) => (
  <label className={cx('block min-w-0', className)}>
    <span className="block mb-1 text-soft font-medium">{label}</span>
    {children}
    {hint && <span className="block mt-1 text-muted">{hint}</span>}
  </label>
);

export const Select: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = ({ className, ...rest }) => (
  <select className={cx(FIELD, className)} {...rest} />
);

export const Checkbox: React.FC<Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> & { children: React.ReactNode }> = ({
  children,
  className,
  ...rest
}) => (
  <label className={cx('inline-flex items-start gap-2', rest.disabled ? 'opacity-45 cursor-not-allowed' : 'cursor-pointer', className)}>
    <input type="checkbox" className="mt-[3px] shrink-0 accent-sky-500" {...rest} />
    <span className="min-w-0">{children}</span>
  </label>
);

export type Tone = 'neutral' | 'accent' | 'pass' | 'fail' | 'warn';

const BADGE_TONE: Record<Tone, string> = {
  neutral: 'bg-raised text-soft border-line-strong',
  accent: 'bg-accent-tint text-accent-ink border-accent',
  pass: 'bg-pass-tint text-pass-ink border-pass',
  fail: 'bg-fail-tint text-fail-ink border-fail',
  warn: 'bg-warn-tint text-warn-ink border-warn',
};

export const Badge: React.FC<React.HTMLAttributes<HTMLSpanElement> & { tone?: Tone }> = ({ tone = 'neutral', className, ...rest }) => (
  <span
    className={cx('inline-flex items-center gap-1 px-1.5 py-px rounded border font-medium whitespace-nowrap', BADGE_TONE[tone], className)}
    {...rest}
  />
);

/** Message inside the page that stays until its cause is gone. */
export const Notice: React.FC<{ tone?: Tone; title?: React.ReactNode; action?: React.ReactNode; children?: React.ReactNode }> = ({
  tone = 'accent',
  title,
  action,
  children,
}) => (
  <div className={cx('rounded-lg border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3', BADGE_TONE[tone])}>
    <div className="min-w-0 max-w-[90ch] text-pretty">
      {title && <div className="font-semibold">{title}</div>}
      {children}
    </div>
    {action}
  </div>
);

/** What to show when there is nothing here yet, and what to do about it. */
export const EmptyState: React.FC<{ title: string; children?: React.ReactNode; action?: React.ReactNode }> = ({ title, children, action }) => (
  <div className="px-6 py-10 flex flex-col items-center text-center gap-1.5">
    <div className="text-sm font-semibold">{title}</div>
    {children && <div className="text-muted max-w-[60ch] text-pretty">{children}</div>}
    {action && <div className="mt-2 flex flex-wrap justify-center gap-2">{action}</div>}
  </div>
);

export const ProgressBar: React.FC<{ value: number; max: number; label: string; className?: string }> = ({ value, max, label, className }) => (
  <div
    role="progressbar"
    aria-label={label}
    aria-valuenow={value}
    aria-valuemin={0}
    aria-valuemax={max}
    className={cx('h-1.5 rounded-full bg-raised overflow-hidden', className)}
  >
    <div className="h-full rounded-full bg-accent-hover transition-all" style={{ width: `${max ? (100 * value) / max : 0}%` }} />
  </div>
);

/** Mutually exclusive choices shown side by side (e.g. Before / After). */
export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: ReadonlyArray<{ value: T; label: React.ReactNode; title?: string }>;
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-lg border border-line-strong bg-inset p-0.5">
      {options.map(o => (
        <button
          key={o.value}
          type="button"
          title={o.title}
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx(
            'px-2.5 py-1 rounded-md font-medium whitespace-nowrap',
            value === o.value ? 'bg-accent text-white' : 'text-muted hover:text-ink'
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** A key on the keyboard. */
export const Kbd: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <kbd className="px-1.5 rounded border border-line-strong bg-inset font-mono text-[0.85em] text-soft">{children}</kbd>
);

/** Collapsed extra controls or details. */
export const Disclosure: React.FC<{ summary: React.ReactNode; defaultOpen?: boolean; className?: string; children: React.ReactNode }> = ({
  summary,
  defaultOpen,
  className,
  children,
}) => (
  <details open={defaultOpen} className={cx('group', className)}>
    <summary className="list-none [&::-webkit-details-marker]:hidden flex items-center gap-1.5 font-medium text-soft hover:text-ink">
      <span aria-hidden className="text-muted transition group-open:rotate-90">▸</span>
      {summary}
    </summary>
    <div className="mt-2.5">{children}</div>
  </details>
);

/**
 * Centered dialog with a title bar. Uses the native <dialog>, which keeps the focus inside, closes on Esc and
 * returns the focus to the element that opened it.
 */
export const Modal: React.FC<{
  title: React.ReactNode;
  onClose: () => void;
  size?: 'sm' | 'lg';
  footer?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, onClose, size = 'lg', footer, children }) => {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) {
      dialog.showModal();
      // The browser focuses the close button; a form should be ready to type into.
      dialog.querySelector<HTMLElement>('[data-dialog-body] :is(input:not([type=file]), textarea, select):enabled')?.focus();
    }
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={e => {
        if (e.target !== e.currentTarget) return; // a file picker inside the dialog also fires "cancel"
        e.preventDefault();
        onClose();
      }}
      onMouseDown={e => {
        if (e.target === e.currentTarget) onClose();
      }}
      className={cx(
        'm-auto p-0 w-[calc(100vw-2rem)] max-h-[85vh] rounded-xl border border-line-strong bg-panel text-ink text-xs overflow-hidden',
        size === 'sm' ? 'max-w-md' : 'max-w-2xl'
      )}
    >
      <div className="max-h-[85vh] flex flex-col">
        <div className="px-4 py-3 border-b border-line flex justify-between items-center gap-3">
          <h2 id={titleId} className="text-sm font-semibold">{title}</h2>
          <RemoveButton label="Close" onClick={onClose} />
        </div>
        <div data-dialog-body className="p-4 overflow-y-auto space-y-3">{children}</div>
        {footer && <div className="px-4 py-3 border-t border-line flex flex-wrap justify-end gap-2">{footer}</div>}
      </div>
    </dialog>
  );
};

interface ConfirmOptions {
  title: string;
  body: React.ReactNode;
  /** The button that goes ahead; name the action ("Delete failure mode"), not "OK". */
  action: string;
  danger?: boolean;
}

/** `await confirm({...})` before something that cannot be undone. Render `dialog` once in the component. */
export function useConfirm() {
  const [request, setRequest] = useState<(ConfirmOptions & { resolve: (ok: boolean) => void }) | null>(null);
  const confirm = useCallback(
    (options: ConfirmOptions) => new Promise<boolean>(resolve => setRequest({ ...options, resolve })),
    []
  );
  const answer = (ok: boolean) => {
    request?.resolve(ok);
    setRequest(null);
  };
  const dialog = request && (
    <Modal
      title={request.title}
      size="sm"
      onClose={() => answer(false)}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)}>
            Cancel
          </Button>
          <Button variant={request.danger ? 'danger' : 'primary'} onClick={() => answer(true)}>
            {request.action}
          </Button>
        </>
      }
    >
      <div className="text-soft text-pretty">{request.body}</div>
    </Modal>
  );
  return { confirm, dialog };
}
