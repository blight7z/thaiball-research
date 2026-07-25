"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, Users, Shield, MessageSquare } from "lucide-react";
import brandLogo from "@/app/newicon.png";
import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";
import { cn } from "@/lib/utils";

const nav = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/players", label: "Players", icon: Users },
  { href: "/teams", label: "Teams", icon: Shield },
  { href: "/chat", label: "Scout Chat", icon: MessageSquare },
];


export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-[var(--card-border)] bg-[var(--card)]">
      <div className="flex items-center gap-2 border-b border-[var(--card-border)] px-5 py-4">
        <div className="flex h-11 w-11 items-center justify-center overflow-hidden rounded-full bg-[#071224]">
          <Image
            src={brandLogo}
            alt=""
            className="h-[92%] w-[92%] -translate-y-[2%] object-contain"
            sizes="44px"
            unoptimized
          />
        </div>
        <div>
          <p className="text-sm font-semibold leading-tight">{BRAND_NAME}</p>
          <p className="text-[10px] text-[var(--muted-foreground)]">{BRAND_TAGLINE}</p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-3">
        {nav.map((item) => {
          const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                active
                  ? "bg-blue-600/15 text-blue-400"
                  : "text-[var(--muted-foreground)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]",
              )}
            >
              <Icon className="h-4 w-4" />
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-[var(--card-border)] p-4">
        <p className="text-[10px] leading-tight text-[var(--muted-foreground)]">
          Player–Team Compatibility &amp; Similarity Decision Support
        </p>
      </div>
    </aside>
  );
}
