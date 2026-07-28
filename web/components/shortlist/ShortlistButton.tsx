"use client";

import { BookmarkPlus, BookmarkX, Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/i18n";
import { cn } from "@/lib/utils";
import {
  useShortlist,
  type ShortlistCandidate,
} from "@/components/shortlist/ShortlistProvider";

interface ShortlistButtonProps {
  player: ShortlistCandidate;
  compact?: boolean;
  iconOnly?: boolean;
  className?: string;
}

export function ShortlistButton({
  player,
  compact = false,
  iconOnly = false,
  className,
}: ShortlistButtonProps) {
  const { translate } = useLanguage();
  const { addPlayer, removePlayer, isSaved, hydrated } = useShortlist();
  const saved = isSaved(player.id);
  const label = saved
    ? translate({ th: "นำออกจากรายการคัดเลือก", en: "Remove from shortlist" })
    : translate({ th: "เพิ่มในรายการคัดเลือก", en: "Add to shortlist" });

  return (
    <Button
      type="button"
      variant={saved ? "secondary" : "outline"}
      size={iconOnly ? "icon" : compact ? "sm" : "default"}
      disabled={!hydrated}
      aria-label={label}
      aria-pressed={saved}
      title={label}
      className={cn(
        saved && "border border-amber-400/25 text-amber-300 hover:text-amber-200",
        iconOnly && "h-8 w-8",
        className,
      )}
      onClick={(event) => {
        event.stopPropagation();
        if (saved) {
          removePlayer(player.id);
        } else {
          addPlayer(player);
        }
      }}
    >
      {saved ? (
        iconOnly ? (
          <Star className="h-4 w-4 fill-current" />
        ) : (
          <BookmarkX className="h-4 w-4" />
        )
      ) : (
        <BookmarkPlus className="h-4 w-4" />
      )}
      {!iconOnly && (
        <span>
          {saved
            ? translate({ th: "บันทึกแล้ว", en: "Saved" })
            : translate({ th: "คัดเลือก", en: "Shortlist" })}
        </span>
      )}
    </Button>
  );
}
