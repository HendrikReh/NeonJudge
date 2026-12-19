import React from 'react';

/** Join class names, skipping empty parts. */
export const cx = (...parts: Array<string | false | null | undefined>): string => parts.filter(Boolean).join(' ');

// Shared Tailwind class strings (use with cx when an element needs extra classes).
export const CARD = 'bg-slate-900 border border-slate-800 rounded-xl';
export const INSET = 'p-3 rounded-lg bg-slate-950 border border-slate-800';
export const FIELD = 'w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5';
export const BUTTON_PRIMARY = 'px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium';
export const BUTTON_SECONDARY = 'px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700';

type DivProps = React.HTMLAttributes<HTMLDivElement>;

/** Dark panel used for every page section. */
export const Card: React.FC<DivProps & { as?: 'div' | 'section' | 'article' }> = ({ as: Tag = 'div', className, ...rest }) => (
  <Tag className={cx(CARD, className)} {...rest} />
);

export const Button: React.FC<React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' }> = ({
  variant = 'primary',
  className,
  ...rest
}) => <button className={cx(variant === 'primary' ? BUTTON_PRIMARY : BUTTON_SECONDARY, className)} {...rest} />;

export const TextInput: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = ({ className, ...rest }) => (
  <input className={cx(FIELD, className)} {...rest} />
);

export const Select: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = ({ className, ...rest }) => (
  <select className={cx(FIELD, className)} {...rest} />
);

const SEGMENTED = {
  md: {
    wrap: 'inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5',
    button: 'px-2.5 py-1 rounded-md font-medium capitalize',
    idle: 'text-slate-400 hover:text-slate-200',
  },
  sm: {
    wrap: 'inline-flex rounded border border-slate-700 bg-slate-900 p-0.5',
    button: 'px-2 py-0.5 rounded font-medium',
    idle: 'text-slate-400',
  },
} as const;

/** Mutually exclusive buttons (e.g. Focus / Stack / Two-Up). */
export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  size = 'md',
}: {
  options: ReadonlyArray<{ value: T; label: React.ReactNode }>;
  value: T;
  onChange: (value: T) => void;
  size?: keyof typeof SEGMENTED;
}) {
  const s = SEGMENTED[size];
  return (
    <div className={s.wrap}>
      {options.map(o => (
        <button key={o.value} onClick={() => onChange(o.value)} className={`${s.button} ${value === o.value ? 'bg-sky-600 text-white' : s.idle}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Centered overlay dialog with a title bar and a Close button. */
export const Modal: React.FC<{ title: React.ReactNode; onClose: () => void; children: React.ReactNode }> = ({ title, onClose, children }) => (
  <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
    <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-800 flex justify-between items-center">
        <h3 className="text-sm font-semibold">{title}</h3>
        <button onClick={onClose} className="px-2.5 py-1 rounded border border-slate-700">
          Close
        </button>
      </div>
      <div className="p-4 overflow-y-auto space-y-3">{children}</div>
    </div>
  </div>
);
