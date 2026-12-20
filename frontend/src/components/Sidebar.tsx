import {
  LayoutDashboard,
  Scale,
  CalendarClock,
  RadioTower,
  FlaskConical,
  Info,
  Wind,
  Settings,
} from "lucide-react";

export interface NavItem {
  id: string;
  label: string;
  icon: React.ReactNode;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-5 w-5" /> },
  { id: "windows", label: "Practice windows", icon: <CalendarClock className="h-5 w-5" /> },
  { id: "grounds", label: "Ground comparison", icon: <Scale className="h-5 w-5" /> },
  { id: "stations", label: "Station evidence", icon: <RadioTower className="h-5 w-5" /> },
  { id: "demo", label: "Stale-station demo", icon: <FlaskConical className="h-5 w-5" /> },
  { id: "about", label: "Captain advisory", icon: <Info className="h-5 w-5" /> },
];

interface Props {
  active: string;
  onNavigate: (id: string) => void;
}

export default function Sidebar({ active, onNavigate }: Props) {
  return (
    <>
      {/* Desktop labeled sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-52 flex-col bg-side-900 lg:flex">
        <button
          onClick={() => onNavigate("overview")}
          className="flex items-center gap-3 px-5 pb-6 pt-6 text-left"
          aria-label="CreaseClear home"
        >
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-coral to-coral-deep shadow-lg shadow-coral/25">
            <Wind className="h-5 w-5 text-white" />
          </span>
          <span className="font-display text-xl font-bold tracking-tight text-white">
            Crease<span className="text-coral">Clear</span>
          </span>
        </button>

        <nav className="flex flex-1 flex-col gap-1.5 px-3" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => {
            const isActive = active === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                aria-label={item.label}
                aria-current={isActive ? "page" : undefined}
                className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[13px] font-semibold transition ${
                  isActive
                    ? "bg-[#e8ecf4] text-navy-900 shadow-sm"
                    : "text-navy-300 hover:bg-side-800 hover:text-white"
                }`}
              >
                <span className="shrink-0 [&>svg]:h-5 [&>svg]:w-5">{item.icon}</span>
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex flex-col gap-1.5 border-t border-side-line px-3 py-4">
          <button
            onClick={() => onNavigate("about")}
            aria-label="Settings and about"
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[13px] font-semibold text-navy-300 transition hover:bg-side-800 hover:text-white"
          >
            <span className="shrink-0 [&>svg]:h-5 [&>svg]:w-5">
              <Settings className="h-5 w-5" />
            </span>
            <span>Settings</span>
          </button>
          <div className="flex items-center gap-3 px-3 py-1.5">
            <div
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-navy-500 to-navy-700 text-[11px] font-bold text-white"
              aria-hidden="true"
            >
              CC
            </div>
            <div className="min-w-0">
              <p className="truncate text-[13px] font-semibold text-white">CreaseClear</p>
              <p className="text-[11px] text-navy-400">Ground intelligence</p>
            </div>
          </div>
        </div>
      </aside>

      {/* Mobile top bar */}
      <div className="sticky top-0 z-30 bg-side-900 lg:hidden">
        <div className="flex items-center gap-3 px-4 py-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-coral to-coral-deep">
            <Wind className="h-4 w-4 text-white" />
          </div>
          <div className="text-base font-extrabold tracking-tight text-white">
            Crease<span className="text-coral">Clear</span>
          </div>
          <span className="ml-auto text-[10px] font-bold uppercase tracking-widest text-navy-400">
            Ground intelligence
          </span>
        </div>
        <nav className="flex gap-1.5 overflow-x-auto px-3 pb-2.5" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                active === item.id
                  ? "bg-[#e8ecf4] text-navy-900"
                  : "bg-side-800 text-navy-300"
              }`}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </nav>
      </div>
    </>
  );
}
