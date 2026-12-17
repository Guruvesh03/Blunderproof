import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

export function FlipIcon(props: IconProps) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" {...props}>
      <path d="M3 5h8l-2.5-2.5M13 11H5l2.5 2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function StepFirstIcon(props: IconProps) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" {...props}>
      <path d="M4 3v10M12 3L6.5 8 12 13" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function StepPrevIcon(props: IconProps) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" {...props}>
      <path d="M10.5 3L5.5 8l5 5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function StepNextIcon(props: IconProps) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" {...props}>
      <path d="M5.5 3l5 5-5 5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function StepLastIcon(props: IconProps) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" {...props}>
      <path d="M12 3v10M4 3l5.5 5L4 13" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
