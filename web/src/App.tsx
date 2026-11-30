import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { createBrowserRouter, createHashRouter, RouterProvider, type RouteObject } from "react-router-dom";
import { makeQueryClient } from "./api/queries";
import { Layout } from "./components/Layout";
import { Skeleton } from "./components/States";
import { DEMO } from "./config";
import { Dashboard } from "./pages/Dashboard";

// The dashboard loads with the app; every other page loads on first visit, in its own chunk.
const RunPage = lazy(() => import("./pages/RunPage").then((m) => ({ default: m.RunPage })));
const RunsList = lazy(() => import("./pages/RunsList").then((m) => ({ default: m.RunsList })));
const NewRun = lazy(() => import("./pages/NewRun").then((m) => ({ default: m.NewRun })));
const EvalsList = lazy(() => import("./pages/Evals").then((m) => ({ default: m.EvalsList })));
const EvalDetail = lazy(() => import("./pages/Evals").then((m) => ({ default: m.EvalDetail })));
const EvalCompare = lazy(() => import("./pages/Evals").then((m) => ({ default: m.EvalCompare })));
const CasesList = lazy(() => import("./pages/Cases").then((m) => ({ default: m.CasesList })));
const CaseDetail = lazy(() => import("./pages/Cases").then((m) => ({ default: m.CaseDetail })));
const Settings = lazy(() => import("./pages/Settings").then((m) => ({ default: m.Settings })));
const NotFound = lazy(() => import("./pages/Settings").then((m) => ({ default: m.NotFound })));

const page = (node: ReactNode) => (
  <Suspense fallback={<div className="page"><Skeleton lines={6} label="Loading the page" /></div>}>{node}</Suspense>
);

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Dashboard /> },
      { path: "/runs", element: page(<RunsList />) },
      { path: "/runs/new", element: page(<NewRun />) },
      { path: "/runs/:id", element: page(<RunPage />) },
      { path: "/evals", element: page(<EvalsList />) },
      { path: "/evals/compare", element: page(<EvalCompare />) },
      { path: "/evals/:name", element: page(<EvalDetail />) },
      { path: "/cases", element: page(<CasesList />) },
      { path: "/cases/:id", element: page(<CaseDetail />) },
      { path: "/settings", element: page(<Settings />) },
      { path: "*", element: page(<NotFound />) },
    ],
  },
];

// The demo is static hosting under an unknown sub-path, so it routes in the URL hash.
const router = DEMO ? createHashRouter(routes) : createBrowserRouter(routes);

export function App() {
  const [client] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
