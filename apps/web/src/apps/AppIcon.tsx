/** An app's gallery icon (HELP-6): one of the names the server accepts (services/apps.py ICONS); '' or an unknown
 * name draws the default. */
import {
  AppWindow, BarChart3, Briefcase, Calendar, ClipboardList, FileText, Globe, Lightbulb, List, Mail, MessageSquare, Search,
  Shield, Sparkles, Users, type LucideIcon,
} from "lucide-react";

export const APP_ICONS: Record<string, LucideIcon> = {
  sparkles: Sparkles, "file-text": FileText, mail: Mail, search: Search, chart: BarChart3, users: Users, shield: Shield,
  calendar: Calendar, message: MessageSquare, briefcase: Briefcase, lightbulb: Lightbulb, list: List, globe: Globe,
  clipboard: ClipboardList,
};

export function AppIcon({ name, size = 18 }: { name: string; size?: number }) {
  const Icon = APP_ICONS[name] ?? AppWindow;
  return <Icon size={size} strokeWidth={1.8} aria-hidden style={{ flex: "none" }} />; // a long title beside it does not squeeze it
}
