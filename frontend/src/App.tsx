import { createHashRouter, RouterProvider } from 'react-router-dom';
import { Layout } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { ClaimsPage } from './pages/ClaimsPage';
import { ClaimDetailPage } from './pages/ClaimDetailPage';
import { SubmitPage } from './pages/SubmitPage';
import { ReviewPage } from './pages/ReviewPage';
import { SystemPage } from './pages/SystemPage';
import { NotFoundPage } from './pages/NotFoundPage';

// Hash routing: the portal is served as static files by Spring Boot, which then needs no
// fallback rule for client-side routes.
const router = createHashRouter([
  {
    path: '/',
    element: <Layout />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: 'claims', element: <ClaimsPage /> },
      { path: 'claims/:claimId', element: <ClaimDetailPage /> },
      { path: 'submit', element: <SubmitPage /> },
      { path: 'review', element: <ReviewPage /> },
      { path: 'review/:claimId', element: <ReviewPage /> },
      { path: 'system', element: <SystemPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
