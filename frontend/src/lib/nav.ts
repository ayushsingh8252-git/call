import { Activity, CalendarClock, House, Inbox, PhoneCall, Plug, Settings, Users, type LucideIcon } from "lucide-react";

export const NAV: readonly (readonly [string, string, LucideIcon])[] = [
  ["/overview", "Overview", House], ["/workspace", "Lead workspace", Inbox], ["/leads", "All leads", Users], ["/follow-ups", "Follow-ups", CalendarClock],
  ["/calls", "Voice calls", PhoneCall], ["/activity", "AI activity", Activity], ["/integrations", "Integrations", Plug], ["/settings", "Settings", Settings],
];
