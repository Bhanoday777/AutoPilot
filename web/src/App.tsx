import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createBrowserRouter, createHashRouter, RouterProvider, type RouteObject } from "react-router-dom";
import { makeQueryClient } from "./api/queries";
import { Layout } from "./components/Layout";
import { DEMO } from "./config";
import { CaseDetail, CasesList } from "./pages/Cases";
import { Dashboard } from "./pages/Dashboard";
import { EvalCompare, EvalDetail, EvalsList } from "./pages/Evals";
import { NewRun } from "./pages/NewRun";
import { RunPage } from "./pages/RunPage";
import { RunsList } from "./pages/RunsList";
import { NotFound, Settings } from "./pages/Settings";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Dashboard /> },
      { path: "/runs", element: <RunsList /> },
      { path: "/runs/new", element: <NewRun /> },
      { path: "/runs/:id", element: <RunPage /> },
      { path: "/evals", element: <EvalsList /> },
      { path: "/evals/compare", element: <EvalCompare /> },
      { path: "/evals/:name", element: <EvalDetail /> },
      { path: "/cases", element: <CasesList /> },
      { path: "/cases/:id", element: <CaseDetail /> },
      { path: "/settings", element: <Settings /> },
      { path: "*", element: <NotFound /> },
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
