
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Toaster } from 'sonner';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider, useTheme } from './context/ThemeContext';
import ProtectedRoute from './components/ProtectedRoute';
import AppLayout from './Layouts/AppLayout';
import PublicLayout from './Layouts/PublicLayout';
import CheckoutLayout from './Layouts/CheckoutLayout';
import Login from './pages/Login';
import Register from './pages/Register';
import { ForgotPassword, ResetPassword, StopEmails, VerifyEmail } from './pages/EmailLinks';
import { CookiePolicyPage, PrivacyPage, TermsPage } from './pages/Legal';
import CookieBanner from './components/CookieBanner';
import MetaPixel from './components/MetaPixel';
import Catalog from './pages/market/Catalog';
import ListingPage from './pages/market/ListingPage';
import CheckoutPage from './pages/market/CheckoutPage';
import SimulatorStart from './pages/market/SimulatorStart';
import AdminHosting from './pages/dev/AdminHosting';
import AdminListings from './pages/dev/AdminListings';
import AdminSimulator from './pages/dev/AdminSimulator';
import NotFound from './pages/NotFound';
import DevDashboard from './pages/DevDashboard';

// Manager Pages
import ManagerOverview from './pages/manager/ManagerOverview';
import Strategies from './pages/manager/Strategies';
import Portfolios from './pages/manager/Portfolios';
import Clients from './pages/manager/Clients';
import Connections from './pages/manager/Connections';
import Install from './pages/manager/Install';
import PortfolioPerformance from './pages/manager/PortfolioPerformance';
import ManagerMarketplace from './pages/manager/ManagerMarketplace';
import Subscriptions from './pages/manager/Subscriptions';
import ManagerEducation from './pages/manager/Education';

// Client Pages
import ClientHome from './pages/client/ClientHome';
import ClientDashboard from './pages/client/ClientDashboard';
import MyLicenses from './pages/client/MyLicenses';
import LicenseDetail from './pages/client/LicenseDetail';
import ClientInstall from './pages/client/ClientInstall';
import MySubscriptionsPage from './pages/client/MySubscriptionsPage';
import ClientAccountPage from './pages/client/ClientAccountPage';
import ClientEducation from './pages/client/Education';
import Simulator, { SimulatorIndex } from './pages/client/Simulator';

function NavigateWrapper() {
  const { user } = useAuth();
  if (user?.role === 'TDM_DEV') return <Navigate to="/dev" replace />;
  if (user?.role === 'MANAGER') return <Navigate to="/manager" replace />;
  return <Navigate to="/client" replace />;
}

// Logged-in clients stay inside AppLayout when browsing portfolios so the sidebar and bottom bar never vanish
function MarketplaceLayout() {
  const { user } = useAuth();
  return user?.role === 'CLIENT' ? <AppLayout /> : <PublicLayout />;
}

// A visitor lands on the marketplace, a signed-in user on their panel
function Home() {
  const { user } = useAuth();
  return <Navigate to={user ? '/dashboard' : '/marketplace'} replace />;
}

function ThemedToaster() {
  const { theme } = useTheme();
  return (
    <Toaster
      theme={theme}
      position="bottom-right"
      mobileOffset={{ bottom: 80 }} // Above the client's tab bar
      toastOptions={{
        classNames: {
          toast: '!bg-popover !text-popover-foreground !border-border !shadow-card',
          description: '!text-muted-foreground',
        },
      }}
    />
  );
}

function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/cadastro" element={<Register />} />
            <Route path="/recuperar-senha" element={<ForgotPassword />} />
            <Route path="/redefinir-senha" element={<ResetPassword />} />
            <Route path="/verificar-email" element={<VerifyEmail />} />
            <Route path="/parar-emails" element={<StopEmails />} />

            {/* Marketplace: uses AppLayout for logged-in clients, PublicLayout for visitors and other roles */}
            <Route element={<MarketplaceLayout />}>
              <Route path="/marketplace" element={<Catalog />} />
              <Route path="/marketplace/:slug" element={<ListingPage />} />
              <Route path="/ambiente-de-testes/:slug" element={<SimulatorStart />} />
            </Route>
            <Route element={<PublicLayout />}>
              <Route path="/termos" element={<TermsPage />} />
              <Route path="/privacidade" element={<PrivacyPage />} />
              <Route path="/cookies" element={<CookiePolicyPage />} />
            </Route>
            <Route element={<CheckoutLayout />}>
              <Route path="/assinar/:slug" element={<CheckoutPage />} />
            </Route>

            {/* TDM_DEV Routes */}
            <Route element={<ProtectedRoute allowedRoles={['TDM_DEV']} />}>
              <Route element={<AppLayout />}>
                <Route path="/dev" element={<DevDashboard />} />
                <Route path="/dev/marketplace" element={<AdminListings />} />
                <Route path="/dev/hosting" element={<AdminHosting />} />
                <Route path="/dev/simulador" element={<AdminSimulator />} />
                <Route path="/dev/education" element={<ManagerEducation />} />
              </Route>
            </Route>

            {/* Manager Routes */}
            <Route element={<ProtectedRoute allowedRoles={['MANAGER']} />}>
              <Route path="/manager" element={<AppLayout />}>
                <Route index element={<ManagerOverview />} />
                <Route path="connections" element={<Connections />} />
                <Route path="strategies" element={<Strategies />} />
                <Route path="portfolios" element={<Portfolios />} />
                <Route path="portfolios/:id/performance" element={<PortfolioPerformance />} />
                <Route path="clients" element={<Clients />} />
                <Route path="install" element={<Install />} />
                <Route path="marketplace" element={<ManagerMarketplace />} />
                <Route path="subscriptions" element={<Subscriptions />} />
                <Route path="education" element={<ManagerEducation />} />
              </Route>
            </Route>

            {/* Client Routes */}
            <Route element={<ProtectedRoute allowedRoles={['CLIENT']} />}>
              <Route path="/client" element={<AppLayout />}>
                <Route index element={<ClientHome />} />
                <Route path="results" element={<ClientDashboard />} />
                <Route path="licenses" element={<MyLicenses />} />
                <Route path="licenses/:id" element={<LicenseDetail />} />
                <Route path="subscriptions" element={<MySubscriptionsPage />} />
                <Route path="account" element={<ClientAccountPage />} />
                <Route path="hosting" element={<Navigate to="/client/subscriptions" replace />} />
                <Route path="install" element={<ClientInstall />} />
                <Route path="simulador" element={<SimulatorIndex />} />
                <Route path="simulador/:id" element={<Simulator />} />
                <Route path="education" element={<ClientEducation />} />
                <Route path="education/:lessonId" element={<ClientEducation />} />
              </Route>
            </Route>

            <Route element={<ProtectedRoute />}>
              <Route path="/dashboard" element={<NavigateWrapper />} />
            </Route>

            <Route path="/" element={<Home />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
          <CookieBanner />
          <MetaPixel />
        </BrowserRouter>
        <ThemedToaster />
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
