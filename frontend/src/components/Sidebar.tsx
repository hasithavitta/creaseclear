import {
  LayoutDashboard,
  Scale,
  CalendarClock,
  RadioTower,
  FlaskConical,
  Info,
  Wind,
} from "lucide-react";

export interface NavItem {
  id: string;
  label: string;
  icon: React.ReactNode;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { id: "grounds", label: "Ground comparison", icon: <Scale className="h-4 w-4" /> },
  { id: "windows", label: "Practice windows", icon: <CalendarClock className="h-4 w-4" /> },
  { id: "stations", label: "Station evidence", icon: <RadioTower className="h-4 w-4" /> },
  { id: "demo", label: "Stale-station demo", icon: <FlaskConical className="h-4 w-4" /> },
  { id: "about", label: "Captain advisory", icon: <Info className="h-4 w-4" /> },
];

interface Props {
  active: string;
  onNavigate: (id: string) => void;
}

export default function Sidebar({ active, onNavigate }: Props) {
  return (
    <>
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col bg-side-900 lg:flex">
        <div className="flex items-center gap-3 px-5 pb-6 pt-7">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-accent-dark shadow-lg shadow-accent/20">
            <Wind className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="text-lg font-extrabold tracking-tight text-white">
              Crease<span className="text-accent">Clear</span>
            </div>
            <div className="text-[10px] font-medium uppercase tracking-[0.18em] text-navy-400">
              Ground intelligence
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => {
            const isActive = active === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                className={`group flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-side-700 text-white shadow-inner"
                    : "text-navy-300 hover:bg-side-800 hover:text-white"
                }`}
              >
                <span
                  className={`transition ${isActive ? "text-accent" : "text-navy-400 group-hover:text-navy-200"}`}
                >
                  {item.icon}
                </span>
                {item.label}
                {isActive && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-accent" />}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-side-line px-5 py-4">
          <p className="text-[10px] leading-relaxed text-navy-400">
            Uncertainty-aware air-quality intelligence for cricket practice.
          </p>
        </div>
      </aside>

      {/* Mobile top bar with brand + section chips */}
      <div className="sticky top-0 z-30 bg-side-900 lg:hidden">
        <div className="flex items-center gap-3 px-4 py-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-accent to-accent-dark">
            <Wind className="h-4 w-4 text-white" />
          </div>
          <div className="text-base font-extrabold text-white">
            Crease<span className="text-accent">Clear</span>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-2" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition ${
                active === item.id
                  ? "bg-accent text-navy-950"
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
