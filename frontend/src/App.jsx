import { useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router";
import Login from "./pages/Login/Login";
import Register from "./pages/Register/Register";
import Onboarding from "./pages/Onboarding/Onboarding";
import ForgotPassword from "./pages/Auth/ForgotPassword";
import VerifyResetCode from "./pages/Auth/VerifyResetCode";
import ResetPassword from "./pages/Auth/ResetPassword";
import Landing from "./pages/Landing/Landing";
import Dashboard from "./pages/Dashboard/Dashboard";
import DailyEntry from "./pages/DailyEntry/DailyEntry";
import TrainingPlan from "./pages/TrainingPlan/TrainingPlan";
import ProtectedRoute from "./routes/ProtectedRoute";
import Research from "./pages/Research/Research";
import Profile from "./pages/Profile/Profile";
import Analytics from "./pages/Analytics/Analytics";
import History from "./pages/History/History";
import Planner from "./pages/Planner/Planner";
import { applyTheme, getGuestTheme, fetchAccountTheme} from "./utils/theme";

const API_URL = (
  process.env.REACT_APP_API_URL?.trim() || "http://localhost:8888"
).replace(/\/+$/, "");


function ThemeLoader() {
  const location = useLocation();

  useEffect(() => {
    let cancelled = false;

    async function loadTheme() {
      const token = localStorage.getItem("access_token");

      // Guest pages use the last saved local theme.
      const guestPaths = [
        "/",
        "/login",
        "/register",
        "/forgot-password",
        "/verify-reset-code",
        "/reset-password",
      ];

      const isGuestPage = guestPaths.includes(location.pathname);

      if (isGuestPage || !token) {
        applyTheme(getGuestTheme());
        return;
      }

      // Authenticated pages use the theme saved for this account.
      try {
        const accountTheme = await fetchAccountTheme(API_URL, {
          Authorization: `Bearer ${token}`,
        });

        if (!cancelled) {
          applyTheme(accountTheme);
        }
      } catch (error) {
        console.error("Could not load account theme:", error);

        if (!cancelled) {
          // Keep the currently applied theme if the backend request fails.
          // Do not force light mode.
          applyTheme(getGuestTheme());
        }
      }
    }

    loadTheme();

    return () => {
      cancelled = true;
    };
  }, [location.pathname]);

  return null;
}


function App() {
  useEffect(() => {
    const apiUrl = process.env.REACT_APP_API_URL?.trim().replace(/\/+$/, "");
    if (!apiUrl) return;

    // Start waking the backend as soon as someone opens the site.
    void fetch(`${apiUrl}/`, { cache: "no-store" }).catch(() => {
      // API calls still handle their own errors if the backend is unavailable.
    });
  }, []);

  return (
    <BrowserRouter>
      <ThemeLoader />
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />

        {/* Onboarding checks the backend itself and redirects if already done */}
        <Route
          path="/onboarding"
          element={
            <ProtectedRoute requireOnboarding={false}>
              <Onboarding />
            </ProtectedRoute>
          }
        />

        <Route
          path="/entry"
          element={
            <ProtectedRoute>
              <DailyEntry />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <Dashboard />
            </ProtectedRoute>
          }
        />
        <Route path="/training-plan" element={<ProtectedRoute><TrainingPlan /></ProtectedRoute>}/>
        <Route path="/planner" element={<ProtectedRoute><Planner /></ProtectedRoute>}/>
        <Route path="/analytics" element={<ProtectedRoute><Analytics/></ProtectedRoute>}/>
        <Route path="/research" element={<ProtectedRoute><Research /></ProtectedRoute>}/>
        <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
        <Route path="/history" element={<ProtectedRoute><History/></ProtectedRoute>}/>

        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/verify-reset-code" element={<VerifyResetCode />} />
        <Route path="/reset-password" element={<ResetPassword />} />

        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
