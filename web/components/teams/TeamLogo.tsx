"use client";

import { useState } from "react";
import Image from "next/image";

interface TeamLogoProps {
  name: string;
  logo?: string | null;
  color?: string | null;
  size?: number;
  className?: string;
}

/**
 * Team logo with graceful fallback to a colored initial badge.
 * - If `logo` URL is provided and loads successfully, render the image.
 * - Otherwise, fall back to a rounded square with the team color + first letter.
 */
export function TeamLogo({
  name,
  logo,
  color,
  size = 64,
  className = "",
}: TeamLogoProps) {
  const [failed, setFailed] = useState(false);

  if (logo && !failed) {
    return (
      <div
        className={`flex items-center justify-center shrink-0 ${className}`}
        style={{ width: size, height: size }}
      >
        <Image
          src={logo}
          alt={name}
          width={size}
          height={size}
          className="object-contain max-w-full max-h-full"
          style={{ width: size, height: size }}
          onError={() => setFailed(true)}
        />
      </div>
    );
  }

  // Fallback: colored rounded square with initial
  return (
    <div
      className={`flex items-center justify-center rounded-xl shrink-0 ${className}`}
      style={{
        width: size,
        height: size,
        background: color || "#334155",
      }}
    >
      <span
        className="font-bold text-white"
        style={{ fontSize: size * 0.45 }}
      >
        {name.charAt(0)}
      </span>
    </div>
  );
}
