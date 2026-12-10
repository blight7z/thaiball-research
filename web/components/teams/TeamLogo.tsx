interface TeamLogoProps {
  name: string;
  code?: string | null;
  color?: string | null;
  size?: number;
  className?: string;
}

/**
 * Team badge: a rounded square in the team color with a short team code.
 * Club logos are not loaded from external hosts.
 */
export function TeamLogo({
  name,
  code,
  color,
  size = 64,
  className = "",
}: TeamLogoProps) {
  const label = (code || name.replace(/[^A-Za-z]/g, "").slice(0, 3) || "?").toUpperCase();

  return (
    <div
      role="img"
      aria-label={name}
      title={name}
      className={`flex items-center justify-center rounded-xl shrink-0 ${className}`}
      style={{
        width: size,
        height: size,
        background: color || "#334155",
      }}
    >
      <span
        aria-hidden="true"
        className="font-bold tracking-wide text-white"
        style={{ fontSize: size * (label.length > 2 ? 0.3 : 0.38) }}
      >
        {label}
      </span>
    </div>
  );
}
