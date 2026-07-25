import * as React from "react";
import { cn } from "@/lib/utils";

const variants = {
  default: "bg-[var(--primary)] text-[var(--primary-foreground)] hover:bg-blue-600",
  outline: "border border-[var(--card-border)] bg-transparent hover:bg-[var(--accent)] text-[var(--foreground)]",
  ghost: "hover:bg-[var(--accent)] text-[var(--foreground)]",
  secondary: "bg-[var(--accent)] text-[var(--accent-foreground)] hover:bg-slate-700",
};

const sizes = {
  default: "h-9 px-4 py-2 text-sm",
  sm: "h-8 px-3 text-xs",
  lg: "h-11 px-6 text-base",
  icon: "h-9 w-9",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof variants;
  size?: keyof typeof sizes;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "default", ...props }, ref) => (
    <button
      ref={ref}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] disabled:pointer-events-none disabled:opacity-50",
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    />
  ),
);
Button.displayName = "Button";
