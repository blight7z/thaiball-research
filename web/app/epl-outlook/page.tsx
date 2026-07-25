import { redirect } from "next/navigation";

/**
 * The EPL outcome experiment is intentionally excluded from the final
 * academic-demo scope. Keep old bookmarks from exposing the archived UI.
 */
export default function EPLOutlookRetiredPage() {
  redirect("/");
}
