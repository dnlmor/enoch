import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement>

function Icon({ children, ...props }: IconProps) {
  return (
    <svg
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      {children}
    </svg>
  )
}

export const PlusIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M8 3v10M3 8h10" />
  </Icon>
)

export const FileIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4 1.75h5L12.25 5v9.25H4z" />
    <path d="M9 1.75V5h3.25" />
  </Icon>
)

export const TrashIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M2.75 4.25h10.5M6.25 4.25V2.75h3.5v1.5M4.25 4.25l.6 9h6.3l.6-9" />
  </Icon>
)

export const ArrowUpIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M8 13V3M3.75 7.25 8 3l4.25 4.25" />
  </Icon>
)

export const CheckIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m3.5 8.5 3 3 6-7" />
  </Icon>
)

export const ChatIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M2.75 3.25h10.5v7.5H7l-3 2.5v-2.5H2.75z" />
  </Icon>
)

export const SummaryIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 4h10M3 7h10M3 10h6" />
  </Icon>
)

export const CloseIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m4 4 8 8M12 4l-8 8" />
  </Icon>
)

export const MenuIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M2.75 4.5h10.5M2.75 8h10.5M2.75 11.5h10.5" />
  </Icon>
)

/** The Enoch mark: a folded page with a single highlighted line. */
export const EnochMark = (p: IconProps) => (
  <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" {...p}>
    <rect width="20" height="20" rx="5" fill="var(--color-accent)" />
    <path d="M6 5.5h5.5L14 8v6.5H6z" fill="white" />
    <path d="M8 10.5h4" stroke="var(--color-accent)" strokeWidth="1.4" strokeLinecap="round" />
    <path d="M8 12.5h2.5" stroke="#c9bff0" strokeWidth="1.4" strokeLinecap="round" />
  </svg>
)

export function Spinner({ className = '' }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block size-3.5 animate-spin rounded-full border-[1.5px] border-zinc-300 border-t-accent ${className}`}
    />
  )
}

export function Kbd({ children }: { children: React.ReactNode }) {
  return (
    <kbd className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded border border-zinc-200 bg-white px-1 font-sans text-[11px] font-medium text-zinc-500 shadow-[0_1px_0_rgb(0_0_0/0.04)]">
      {children}
    </kbd>
  )
}
