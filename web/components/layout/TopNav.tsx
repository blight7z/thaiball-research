"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  ListChecks,
  MessageSquare,
  Shield,
  Users,
} from "lucide-react";
import brandLogo from "@/app/newicon.png";
import { cn } from "@/lib/utils";
import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";
import { useShortlist } from "@/components/shortlist/ShortlistProvider";

const navItems = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/players", label: "Players", icon: Users },
  { href: "/teams", label: "Teams", icon: Shield },
  { href: "/shortlist", label: "Shortlist", icon: ListChecks },
  { href: "/chat", label: "Scout Chat", icon: MessageSquare },
];

export function TopNav() {
  const pathname = usePathname();
  const { count, hydrated } = useShortlist();

  return (
    <header className="sticky top-0 z-50 border-b border-[var(--card-border)] bg-[var(--background)]/95 backdrop-blur-xl">
      <div className="mx-auto flex max-w-7xl flex-col px-4 sm:px-6 md:h-16 md:flex-row md:items-center md:justify-between lg:px-8">
        <Link
          href="/"
          aria-label={`${BRAND_NAME} home`}
          className="flex h-14 shrink-0 items-center gap-3 md:h-auto"
        >
          <span className="flex h-11 w-11 items-center justify-center overflow-hidden rounded-full bg-[#071224] shadow-lg shadow-blue-950/30">
            <Image
              src={brandLogo}
              alt=""
              className="h-[92%] w-[92%] -translate-y-[2%] object-contain"
              sizes="44px"
              priority
              unoptimized
            />
          </span>
          <span className="leading-tight">
            <span className="block text-sm font-semibold text-white">
              {BRAND_NAME}
            </span>
            <span className="block text-xs text-blue-300">{BRAND_TAGLINE}</span>
          </span>
        </Link>

        <nav
          aria-label="Primary navigation"
          className="-mx-1 flex min-w-0 items-center gap-1 overflow-x-auto pb-2 md:mx-0 md:pb-0"
        >
          {navItems.map(({ href, label, icon: Icon }) => {
            const isActive =
              href === "/" ? pathname === "/" : pathname.startsWith(href);

            return (
              <Link
                key={href}
                href={href}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "flex h-10 shrink-0 items-center gap-2 rounded-lg px-3 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-blue-600/20 text-blue-300"
                    : "text-slate-400 hover:bg-white/5 hover:text-slate-100",
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span>{label}</span>
                {href === "/shortlist" && hydrated && count > 0 && (
                  <span
                    className="flex h-5 min-w-5 items-center justify-center rounded-full bg-blue-500/20 px-1.5 text-[10px] font-semibold text-blue-200"
                    aria-label={`${count} saved player${count === 1 ? "" : "s"}`}
                  >
                    {count}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
