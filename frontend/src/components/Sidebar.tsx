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
      {/* Desktop icon rail */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[4.5rem] flex-col items-center bg-side-900 py-5 lg:flex">
        <button
          onClick={() => onNavigate("overview")}
          className="mb-8 flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-coral to-coral-deep shadow-lg shadow-coral/25"
          aria-label="CreaseClear home"
        >
          <Wind className="h-5 w-5 text-white" />
        </button>

        <nav className="flex flex-1 flex-col items-center gap-2" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => {
            const isActive = active === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                title={item.label}
                aria-label={item.label}
                aria-current={isActive ? "true" : undefined}
                className={`flex h-11 w-11 items-center justify-center rounded-2xl transition ${
                  isActive
                    ? "bg-[#e8ecf4] text-navy-900 shadow-sm"
                    : "text-navy-400 hover:bg-side-800 hover:text-white"
                }`}
              >
                {item.icon}
              </button>
            );
          })}
        </nav>

        <div className="flex flex-col items-center gap-3">
          <button
            onClick={() => onNavigate("about")}
            title="Settings / About"
            aria-label="Settings and about"
            className="flex h-10 w-10 items-center justify-center rounded-full bg-side-700 text-navy-300 ring-2 ring-side-line transition hover:text-white"
          >
            <Settings className="h-4.5 w-4.5" />
          </button>
          <div
            className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-navy-500 to-navy-700 text-xs font-bold text-white"
            title="CreaseClear user"
          >
            CC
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
