import { useId } from "react";

/** Vector AVENQO "A" ribbon mark, drawn from the brand icon so it stays crisp at any size. */
export function BrandMark({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className={className} viewBox="0 0 64 64" role="img" aria-label="AVENQO" focusable="false">
      <defs>
        <linearGradient id={`${id}-l`} x1="0" y1="1" x2="0.7" y2="0">
          <stop offset="0" stopColor="#0f4fe6" />
          <stop offset="1" stopColor="#38d6ff" />
        </linearGradient>
        <linearGradient id={`${id}-r`} x1="0.2" y1="0" x2="0.9" y2="1">
          <stop offset="0" stopColor="#1b3fd8" />
          <stop offset="1" stopColor="#2e7bff" />
        </linearGradient>
        <linearGradient id={`${id}-c`} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#36cfff" />
          <stop offset="1" stopColor="#1648d8" />
        </linearGradient>
      </defs>
      <path d="M22 6h15L19 57H5z" fill={`url(#${id}-l)`} />
      <path d="M38 6l22 51H46L32 22z" fill={`url(#${id}-r)`} />
      <path d="M24 40h14c-4 9-10 15-20 18 6-6 7-11 6-18z" fill={`url(#${id}-c)`} />
    </svg>
  );
}
