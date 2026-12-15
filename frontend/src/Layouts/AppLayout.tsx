
import { useEffect, useState } from 'react';
import { Outlet, NavLink, useLocation, useOutletContext } from 'react-router-dom';
import { Briefcase, Download, FlaskConical, GraduationCap, Inbox, KeyRound, Layers, LayoutDashboard, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Plug, Server, ShieldCheck, Store, User, Users, X, type LucideIcon } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ThemeToggle } from '../components/ThemeToggle';
import { PRIVACY_PATH, TERMS_PATH } from '../components/TermsNotice';
import { COOKIES_PATH, CookiePreferencesButton } from '../components/CookieBanner';
import { cn } from '../lib/utils';

type NavItem = { path: string; label: string; icon: LucideIcon; end?: boolean; short?: string }; // short: the label in the phone's tab bar
type NavSection = { title: string; items: NavItem[] };

// Pages in streaming mode take the whole screen: the sidebar slides away, and a button brings it back
const isImmersivePath = (pathname: string) => /^\/client\/education\/\d+/.test(pathname);
type SidebarControl = { collapsed: boolean; show: () => void };
const RAIL_KEY = 'mirror:sidebar-rail';

// The button that brings the sidebar back, shown only while it is collapsed (and on desktop, where it exists)
export function ShowSidebarButton({ overlay, className }: { overlay?: boolean; className?: string }) {
    const sidebar = useOutletContext<SidebarControl | undefined>();
    if (!sidebar?.collapsed) return null;
    return (
        <button type="button" onClick={sidebar.show} aria-label="Mostrar o menu" title="Mostrar o menu"
            className={cn('hidden h-9 shrink-0 animate-fade-in items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors md:flex',
                overlay ? 'bg-black/50 text-white backdrop-blur hover:bg-black/70' : 'border border-border bg-card text-foreground hover:bg-accent', className)}>
            <PanelLeftOpen className="size-4" />
            <span>Menu</span>
        </button>
    );
}

// Sidebar stays focused on the 4 core areas; Minha conta lives in the sidebar footer and mobile tab bar
const CLIENT_SIDEBAR: NavItem[] = [
    { path: '/client', label: 'Início', icon: LayoutDashboard, end: true },
    { path: '/client/licenses', label: 'Minhas cópias', icon: KeyRound, short: 'Cópias' },
    { path: '/marketplace', label: 'Explorar', icon: Store, short: 'Explorar' },
    { path: '/client/education', label: 'Ajuda e Aulas', icon: GraduationCap, short: 'Ajuda' },
];

const CLIENT_TABS: NavItem[] = [
    ...CLIENT_SIDEBAR,
    { path: '/client/subscriptions', label: 'Minha conta', icon: User, short: 'Conta' },
];

const navByRole: Record<string, NavSection[]> = {
    MANAGER: [
        {
            title: 'Operação',
            items: [
                { path: '/manager', label: 'Visão Geral', icon: LayoutDashboard, end: true },
                { path: '/manager/connections', label: 'Conexões', icon: Plug },
            ],
        },
        {
            title: 'Configuração',
            items: [
                { path: '/manager/strategies', label: 'Estratégias', icon: Layers },
                { path: '/manager/portfolios', label: 'Portfólios', icon: Briefcase },
                { path: '/manager/clients', label: 'Clientes', icon: Users },
                { path: '/manager/install', label: 'Instalação', icon: Download },
            ],
        },
        {
            title: 'Vendas',
            items: [
                { path: '/manager/marketplace', label: 'Vitrine', icon: Store },
                { path: '/manager/subscriptions', label: 'Assinaturas', icon: Inbox },
            ],
        },
        {
            title: 'Conteúdo',
            items: [
                { path: '/manager/education', label: 'Educacional', icon: GraduationCap },
            ],
        },
    ],
    TDM_DEV: [{
        title: 'Administração',
        items: [
            { path: '/dev', label: 'Traders', icon: ShieldCheck, end: true },
            { path: '/dev/marketplace', label: 'Vitrine', icon: Store },
            { path: '/dev/hosting', label: 'Hospedagem', icon: Server },
            { path: '/dev/simulador', label: 'Ambiente de Testes', icon: FlaskConical },
            { path: '/dev/education', label: 'Educacional', icon: GraduationCap },
        ],
    }],
    CLIENT: [
        {
            title: 'Menu',
            items: CLIENT_SIDEBAR,
        },
    ],
};

const roleLabels: Record<string, string> = {
    MANAGER: 'Trader',
    TDM_DEV: 'Administrador',
    CLIENT: 'Cliente',
};

const navLink = 'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all duration-200';
const navIdle = 'text-sidebar-foreground/70 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground';

function Logo({ className }: { className?: string }) {
    return (
        <div className={cn('flex items-baseline gap-2', className)}>
            <span className="font-spartan text-xl font-bold text-sidebar-foreground">trademetric.</span>
            <span className="text-[10px] font-semibold uppercase tracking-widest text-primary">Mirror</span>
        </div>
    );
}

const sideButton = 'rounded-lg p-1.5 text-sidebar-foreground/70 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground';

// rail: only the icons, the label shows on hover; onCollapse shrinks it to the rail (or hides it, in streaming mode), onExpand brings the labels back
function SidebarContent({ onNavigate, onCollapse, onExpand, rail }: { onNavigate?: () => void; onCollapse?: () => void; onExpand?: () => void; rail?: boolean }) {
    const { user, logout } = useAuth();
    const location = useLocation();
    const sections = navByRole[user?.role ?? ''] ?? [];

    return (
        <div className="flex h-full flex-col">
            {rail ? (
                <div className="flex h-16 shrink-0 items-center justify-center border-b border-sidebar-border">
                    <button type="button" onClick={onExpand} aria-label="Expandir o menu" title="Expandir o menu" className={sideButton}>
                        <PanelLeftOpen className="size-5" />
                    </button>
                </div>
            ) : (
                <div className="flex h-16 shrink-0 items-center justify-between border-b border-sidebar-border pl-6 pr-3">
                    <Logo />
                    {onCollapse && (
                        <button type="button" onClick={onCollapse} aria-label="Recolher o menu" title="Recolher o menu" className={sideButton}>
                            <PanelLeftClose className="size-5" />
                        </button>
                    )}
                </div>
            )}

            <nav className={cn('flex flex-1 flex-col overflow-y-auto overflow-x-hidden', rail ? 'gap-3 p-3' : 'gap-6 p-4')}>
                {sections.map((section, i) => (
                    <div key={section.title} className={cn(i > 0 && 'border-t border-sidebar-border', i > 0 && (rail ? 'pt-3' : 'pt-6'))}>
                        {!rail && (
                            <p className="mb-2 px-3 text-xs font-medium uppercase tracking-wider text-sidebar-foreground/50">
                                {section.title}
                            </p>
                        )}
                        <div className="space-y-1">
                            {section.items.map(item => {
                                const accountAlias = item.path === '/client/subscriptions' && location.pathname.startsWith('/client/account');
                                return (
                                    <NavLink
                                        key={item.path}
                                        to={item.path}
                                        end={item.end}
                                        onClick={onNavigate}
                                        title={rail ? item.label : undefined}
                                        aria-label={rail ? item.label : undefined}
                                        className={({ isActive }) =>
                                            cn(navLink, rail && 'justify-center px-0', (isActive || accountAlias) ? 'bg-sidebar-accent text-sidebar-accent-foreground' : navIdle)
                                        }
                                    >
                                        {({ isActive }) => (
                                            <>
                                                <item.icon className={cn('h-4 w-4 shrink-0', (isActive || accountAlias) && 'text-primary')} />
                                                {!rail && item.label}
                                            </>
                                        )}
                                    </NavLink>
                                );
                            })}
                        </div>
                    </div>
                ))}
            </nav>

            <div className={cn('mt-auto space-y-2 border-t border-sidebar-border', rail ? 'p-3' : 'p-4')}>
                {user && (() => {
                    const accountActive = location.pathname.startsWith('/client/subscriptions') || location.pathname.startsWith('/client/account');
                    return rail ? (
                        <div className="flex flex-col items-center gap-2">
                            {user.role === 'CLIENT' && (
                                <NavLink to="/client/subscriptions" onClick={onNavigate} title="Minha conta" aria-label="Minha conta"
                                    className={cn(navLink, 'justify-center px-0 w-full', accountActive ? 'bg-sidebar-accent text-sidebar-accent-foreground' : navIdle)}>
                                    <User className={cn('h-4 w-4 shrink-0', accountActive && 'text-primary')} />
                                </NavLink>
                            )}
                            <ThemeToggle />
                        </div>
                    ) : (
                        <div className="flex items-center justify-between gap-2">
                            {user.role === 'CLIENT' ? (
                                <NavLink to="/client/subscriptions" onClick={onNavigate}
                                    className={cn('min-w-0 flex-1 rounded-lg px-3 py-1.5 transition-colors', accountActive ? 'bg-sidebar-accent text-sidebar-accent-foreground' : 'hover:bg-sidebar-accent/50')}>
                                    <p className="truncate text-xs font-medium text-sidebar-foreground/90" title={user.sub}>{user.sub}</p>
                                    <p className="flex items-center gap-1 text-[11px] text-primary">
                                        <User className="size-3" /> Minha conta
                                    </p>
                                </NavLink>
                            ) : (
                                <div className="min-w-0 px-3 py-1">
                                    <p className="truncate text-xs text-sidebar-foreground/80" title={user.sub}>{user.sub}</p>
                                    <p className="text-[11px] text-sidebar-foreground/50">{roleLabels[user.role] ?? user.role}</p>
                                </div>
                            )}
                            <ThemeToggle />
                        </div>
                    );
                })()}
                <button onClick={logout} title={rail ? 'Sair' : undefined} aria-label={rail ? 'Sair' : undefined}
                    className={cn(navLink, navIdle, 'w-full', rail && 'justify-center px-0')}>
                    <LogOut className="h-4 w-4 shrink-0" />
                    {!rail && 'Sair'}
                </button>
            </div>
        </div>
    );
}

// The client's tabs within reach of the thumb on a phone
function TabBar() {
    const location = useLocation();
    return (
        <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-border bg-card/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
            aria-label="Navegação principal">
            {CLIENT_TABS.map(item => {
                const accountAlias = item.path === '/client/subscriptions' && location.pathname.startsWith('/client/account');
                return (
                    <NavLink key={item.path} to={item.path} end={item.end}
                        className={({ isActive }) => cn('flex flex-col items-center gap-1 px-1 py-2 text-[11px] font-medium',
                            (isActive || accountAlias) ? 'text-primary' : 'text-muted-foreground')}>
                        <item.icon className="size-5" />
                        <span className="max-w-full truncate">{item.short ?? item.label}</span>
                    </NavLink>
                );
            })}
        </nav>
    );
}

export default function AppLayout() {
    const location = useLocation();
    const { user } = useAuth();
    const tabs = user?.role === 'CLIENT';
    const [isMobileOpen, setIsMobileOpen] = useState(false);
    const immersive = isImmersivePath(location.pathname);
    const [collapsed, setCollapsed] = useState(immersive);
    // Entering a page in streaming mode collapses the sidebar (with the slide), leaving it brings it back
    const [wasImmersive, setWasImmersive] = useState(immersive);
    if (wasImmersive !== immersive) {
        setWasImmersive(immersive);
        setCollapsed(immersive);
    }
    const sidebar: SidebarControl = { collapsed, show: () => setCollapsed(false) };
    // Shrunk to the icons by choice, remembered on this browser; streaming pages hide it whole instead
    const [railPref, setRailPref] = useState(() => {
        try { return localStorage.getItem(RAIL_KEY) === '1'; } catch { return false; }
    });
    const rail = railPref && !immersive;
    const setRail = (on: boolean) => {
        setRailPref(on);
        try { localStorage.setItem(RAIL_KEY, on ? '1' : '0'); } catch { /* private mode */ }
    };

    useEffect(() => {
        if (!isMobileOpen) return;
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setIsMobileOpen(false); };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [isMobileOpen]);

    return (
        <div className="min-h-screen bg-background text-foreground">
            {/* Desktop Sidebar */}
            <aside className={cn('fixed left-0 top-0 z-40 hidden h-screen flex-col overflow-hidden whitespace-nowrap border-r border-sidebar-border bg-sidebar transition-[width,transform,visibility] duration-300 ease-in-out md:flex',
                rail ? 'w-[72px]' : 'w-64', collapsed && 'invisible -translate-x-full')} aria-hidden={collapsed || undefined}>
                <SidebarContent rail={rail} onExpand={() => setRail(false)}
                    onCollapse={immersive ? () => setCollapsed(true) : () => setRail(true)} />
            </aside>

            {/* Mobile Header */}
            <header className="sticky top-0 z-30 flex items-center justify-between border-b border-border bg-card px-4 py-3 md:hidden">
                <Logo />
                <button
                    onClick={() => setIsMobileOpen(true)}
                    className="rounded-lg p-2 text-foreground transition-colors hover:bg-accent"
                    aria-label="Abrir menu"
                >
                    <Menu className="h-6 w-6" />
                </button>
            </header>

            {/* Mobile Drawer */}
            <div className={cn('fixed inset-0 z-50 md:hidden', !isMobileOpen && 'pointer-events-none')} aria-hidden={!isMobileOpen}>
                <div
                    className={cn('absolute inset-0 bg-black/60 transition-opacity duration-300', isMobileOpen ? 'opacity-100' : 'opacity-0')}
                    onClick={() => setIsMobileOpen(false)}
                />
                <aside
                    className={cn(
                        'absolute left-0 top-0 h-full w-64 border-r border-sidebar-border bg-sidebar transition-[transform,visibility] duration-300 ease-in-out',
                        isMobileOpen ? 'translate-x-0' : 'invisible -translate-x-full',
                    )}
                >
                    <button
                        onClick={() => setIsMobileOpen(false)}
                        className="absolute right-3 top-4 rounded-lg p-1.5 text-sidebar-foreground/70 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
                        aria-label="Fechar menu"
                    >
                        <X className="h-5 w-5" />
                    </button>
                    <SidebarContent onNavigate={() => setIsMobileOpen(false)} />
                </aside>
            </div>

            {/* Main Content */}
            <main className={cn('flex min-h-[calc(100vh-57px)] flex-col p-4 transition-[margin] duration-300 ease-in-out md:min-h-screen md:p-6',
                collapsed ? 'md:ml-0' : rail ? 'md:ml-[72px]' : 'md:ml-64', tabs && 'pb-24 md:pb-6')}>
                <div className="flex-1 animate-fade-in" key={location.pathname}>
                    <Outlet context={sidebar} />
                </div>
                <footer className="mt-8 border-t border-border pt-6 text-center text-sm text-muted-foreground">
                    <p>© {new Date().getFullYear()} Trademetric. Todos os direitos reservados.</p>
                    <p className="mt-1 flex flex-wrap justify-center gap-x-3 gap-y-1 text-xs">
                        <NavLink to={TERMS_PATH} className="hover:text-foreground">Termos de Uso</NavLink>
                        <NavLink to={PRIVACY_PATH} className="hover:text-foreground">Privacidade</NavLink>
                        <NavLink to={COOKIES_PATH} className="hover:text-foreground">Cookies</NavLink>
                        <CookiePreferencesButton />
                    </p>
                </footer>
            </main>
            {tabs && <TabBar />}
        </div>
    );
}
