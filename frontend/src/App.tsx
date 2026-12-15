import { NavLink, Route, Routes } from "react-router-dom";
import Slate from "./pages/Slate";
import Game from "./pages/Game";
import Players from "./pages/Players";
import PlayerProfile from "./pages/PlayerProfile";
import Rosters from "./pages/Rosters";
import Teams from "./pages/Teams";
import TeamProfile from "./pages/TeamProfile";
import Outlook from "./pages/Outlook";
import Model from "./pages/Model";

const navItems = [
  { to: "/", label: "Slate" },
  { to: "/players", label: "Players" },
  { to: "/rosters", label: "Rosters" },
  { to: "/teams", label: "Teams" },
  { to: "/outlook", label: "Outlook" },
  { to: "/model", label: "Model" },
];

export default function App() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-6">
            <NavLink to="/" className="text-lg font-bold tracking-tight text-white">
              NBA <span className="text-emerald-400">Edge</span>
            </NavLink>
            <nav className="flex items-center gap-1">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                      isActive
                        ? "bg-slate-800 text-white"
                        : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>
          <span className="hidden text-xs text-slate-500 sm:inline">
            Proof Sports + ESPN + FanDuel · ML & Spreads
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        <Routes>
          <Route path="/" element={<Slate />} />
          <Route path="/game/:gameId" element={<Game />} />
          <Route path="/players" element={<Players />} />
          <Route path="/players/:playerId" element={<PlayerProfile />} />
          <Route path="/rosters" element={<Rosters />} />
          <Route path="/teams" element={<Teams />} />
          <Route path="/teams/:teamAbbr" element={<TeamProfile />} />
          <Route path="/outlook" element={<Outlook />} />
          <Route path="/model" element={<Model />} />
        </Routes>
      </main>
    </div>
  );
}
